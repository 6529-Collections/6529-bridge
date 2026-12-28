"""Recheck saved inputs, receipt summaries and controls without a running EVM."""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.evidence import receipts
from research.stock_recovery.audit import inspect, retained
from research.stock_recovery.builder import encode_link
from research.stock_recovery.meter import FEED_HASH, event_fields
from research.stock_recovery.run import charge
from research.stock_refresh.producer import ROUTE, START, digest
from research.stock_refresh.replay import MIDNIGHT, read_reference
from research.stock_small.archive import Archive
from tools.r19.compact import hx, read

from .links import LATER, C, D
from .replay import PATHS, PREP, read_links


def audit(reference, folder, work):
    manifest, links = read_links(folder)
    before = read_reference(reference)
    route = read(reference / "run.json")["route"]
    prepared = read(work / "prepared.json")
    rows = prepared["transactions"]
    check(
        prepared["route"] == digest(route) == ROUTE
        and receipts(rows) == prepared["receipts"]
        and prepared["deploy"] == charge(rows[:2])
        and prepared["prepare"] == charge(rows[2:])
        and rows[1]["runtimeHash"] == FEED_HASH,
        "unexpected common prefix",
    )
    for deployment in rows[:2]:
        retained(work, deployment)
    body = sha256()
    previous = None
    genesis = manifest["genesis"]
    for item, ref, s in zip(rows[2:], before, route["handover"], strict=True):
        data = retained(work, item)
        check(
            item["action"] == "prepare"
            and data == retained(reference, ref)
            and item["status"] == 1
            and item["acceptedHeight"] == 0
            and item["acceptedRoot"] == genesis
            and item["gas"] == ref["gas"],
            "changed preparation",
        )
        inspect(data, dict(item, counts=ref["counts"]), s, genesis, previous)
        body.update(len(data).to_bytes(4, "big") + data)
        previous = s
    check(body.hexdigest() == PREP == prepared["digest"], "changed preparation order")
    summary = read(work / "compare.json")
    for label, sequence in PATHS.items():
        path = work / label
        report = read(path / "branch.json")
        updates = report["transactions"]
        published, duplicate = updates[:-1], updates[-1]
        check(
            receipts(rows + updates) == report["receipts"]
            and charge([r for r in published if r["epoch"] <= C])
            == report["throughC"]
            == summary[label],
            "receipt inventory",
        )
        old, parent, sender = 0, genesis, rows[-1]["sender"]
        for item, epoch in zip(published, sequence, strict=True):
            link = links[old, epoch]
            s = manifest["items"][str(epoch)]["selection"]
            row = Archive.row(link, s)
            expected = keccak(b"advance(bytes)")[:4] + encode(
                ["bytes"], [encode_link(link)]
            )
            check(
                retained(path, item) == expected
                and item["status"] == 1
                and item["sender"] != sender
                and item["previous"] == old
                and item["previousRoot"] == parent
                and item["originHeight"] == previous["height"]
                and item["originRoot"] == previous["root"]
                and item["acceptedHeight"] == s["height"]
                and item["acceptedRoot"] == s["root"]
                and item["acceptedState"] == row["stateCommitment"]
                and event_fields(s, False, row) == (item["logs"], item["events"]),
                "publication mismatch",
            )
            cut = LATER.slot if epoch == D else s["supportSlot"]
            check(
                item["timestamp"] == MIDNIGHT + (cut - START) * 30 + 12
                and item["sourceCut"] == cut
                and item["supportSlot"] == s["supportSlot"] <= cut
                and item["controls"]
                == ["BadOpening()", "BadWitness()"] + (["BadPath()"] if old else []),
                "wrong availability or controls",
            )
            if epoch == C:
                check(
                    report["rootC"] == s["root"]
                    and report["stateC"] == row["stateCommitment"],
                    "wrong C",
                )
            old, parent, sender = epoch, s["root"], item["sender"]
        check(
            retained(path, duplicate) == expected
            and duplicate["status"] == 0
            and not duplicate["logs"]
            and duplicate["revertSelector"] == hx(keccak(b"BadLink()")[:4])
            and duplicate["acceptedHeight"] == old * 8
            and duplicate["sender"] != sender,
            "wrong duplicate",
        )
        print(label, summary[label], report["receipts"]["orderedSha256"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("reference", "links", "work"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    audit(args.reference, args.links, args.work)
