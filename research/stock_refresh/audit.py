"""Cross-check retained receipts, preparations, candidate proofs and the single publication."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.evidence import receipts
from research.stock_recovery.audit import inspect, retained
from research.stock_recovery.meter import CLOCKS
from research.stock_recovery.run import charge
from research.stock_windows.select import FIRST
from tools.r19.compact import hx
from tools.r19.compact_cost import SEE
from tools.r19.sepolia import raw

from .producer import DAYS, EXPECTED, ROUTE, SLICES, SLOTS, START
from .replay import (
    BLOCK_SECONDS,
    BUILD_SECONDS,
    MIDNIGHT,
    projected,
    read_reference,
    unpack,
)


def preparation_ranges(sessions):
    check(len(sessions) == len(SLOTS), "unexpected restart count")
    last = None
    for session, (slot, (begin, end)) in zip(sessions, SLICES.items(), strict=True):
        check(
            session["tip"] == slot
            and session["pin"] == SLOTS[slot]
            and session["route"] == ROUTE
            and session["begin"]["day"] == FIRST + begin
            and session["end"]["day"] == FIRST + end
            and (last is None or last == session["begin"])
            and session["begin"]["accepted"] == session["end"]["accepted"]
            and 0 < session["elapsedMs"] <= BUILD_SECONDS * 1000,
            "wrong resume point",
        )
        last = session["end"]
        yield slot, begin, end


def advance_bytes(work, offer):
    packet = (work / "advance.bin").read_bytes()
    check(
        sha256(packet).hexdigest()
        == offer["sha256"]
        == EXPECTED[offer["selection"]["epoch"]],
        "different queued input",
    )
    return keccak(b"advance(bytes)")[:4] + encode(["bytes"], [packet])


def check_link(work, tx, offered, folder, filename, genesis, prior):
    link, row = unpack(folder, filename, offered)
    data = retained(work, tx)
    entries = link[3]
    counts = [
        offered["selection"]["weight"],
        sum(r[-1] for r in entries),
        sum(r[-1] for r in entries if r[1]),
        sum(r[-1] for r in entries if r[2]),
    ]
    origin = {
        "height": row["height"],
        "originHeight": prior["height"] if prior else 0,
        "originRoot": prior["root"] if prior else genesis,
        "counts": counts,
    }
    check(
        tx["status"] == 1
        and tx["to"] == SEE
        and tx["epoch"] == offered["selection"]["epoch"]
        and (folder / filename).read_bytes() == decode(["bytes"], data[4:])[0],
        "different successful input",
    )
    inspect(data, {**tx, **origin}, offered["selection"], genesis, prior)


def audit(work, reference):
    original = read_reference(reference)
    report = json.loads((work / "evidence.json").read_bytes())
    tx = report["transactions"]
    sessions = report["sessions"]
    check(
        len(tx) == DAYS + 6
        and report["receipts"] == receipts(tx)
        and report["bootstrap"] == hx(CLOCKS["y"].pin),
        "unexpected receipt set",
    )
    init, preps, pub, failed = tx[:2], tx[2:-4], tx[-4], tx[-3:]
    for name, group in (
        ("setup", init),
        ("preparations", preps),
        ("publication", [pub]),
        ("success", preps + [pub]),
        ("refused", failed),
    ):
        check(charge(group) == report[name], "wrong charge")
    for deployment in init:
        retained(work, deployment)
        check(deployment["status"] == 1, "unsuccessful deployment")
    genesis = sessions[0]["begin"]["accepted"]
    check(
        init[1]["runtimeHash"] == CLOCKS["y"].runtime
        and raw(init[1]["logs"][0]["data"])[32:] == raw(genesis),
        "bootstrap mismatch",
    )
    previous = None
    candidates = []
    for worker, (slot, begin, end) in enumerate(preparation_ranges(sessions)):
        folder = work / str(slot)
        full = json.loads((folder / "offer.json").read_bytes())
        check(
            all(
                full[key] == value
                for key, value in sessions[worker].items()
                if key != "elapsedMs"
            ),
            "different session report",
        )
        preparations = full["preparations"]
        check(len(preparations) == end - begin, "wrong installment count")
        for j, item in enumerate(preparations, begin):
            mined = preps[j]
            target = item["selection"]
            check(
                mined["day"] == FIRST + j
                and mined["acceptedHeight"] == 0
                and mined["acceptedRoot"] == genesis
                and mined["action"] == "prepare"
                and mined["seat"] == worker % 2
                and target["supportSlot"] <= slot
                and mined["gas"] == original[j]["gas"]
                and mined["sha256"] == original[j]["sha256"]
                and mined["timestamp"]
                == MIDNIGHT
                + (slot - START) * 30
                + BUILD_SECONDS
                + (j + 1 - begin) * BLOCK_SECONDS,
                "wrong intermediate state or time",
            )
            check_link(work, mined, item, folder, f"prepare-{j}.bin", genesis, previous)
            previous = target
        if full["proposal"]:
            candidates.append((folder, full["proposal"]))
    check(
        len(candidates) == len(report["choices"]) == 3
        and len({i["sender"] for i in preps}) == 2,
        "wrong offers or relay count",
    )
    check(
        pub["timestamp"]
        == report["timestamp"]
        == preps[-1]["timestamp"] + BLOCK_SECONDS
        and pub["sender"] != preps[-1]["sender"]
        and pub["action"] == "advance"
        and pub["epoch"] == report["acceptedEpoch"] == max(EXPECTED)
        and pub["acceptedHeight"] == report["acceptedHeight"] == START + 48,
        "wrong publication",
    )
    folder, chosen = candidates[-1]
    check_link(work, pub, chosen, folder, "advance.bin", genesis, previous)
    for (folder, entry), tx, preview in zip(
        candidates, failed, report["choices"], strict=True
    ):
        link, row = unpack(folder, "advance.bin", entry)
        epoch = link[0][1][4]
        check(
            entry["selection"]["supportSlot"] == int(folder.name)
            and preview
            == {
                "epoch": epoch,
                "root": row["root"],
                "stateRoot": row["stateCommitment"],
                "inputSha256": entry["sha256"],
                "timeMs": row["timeMs"],
                **projected(row["timeMs"], pub["timestamp"]),
            }
            and tx["revertSelector"] == hx(keccak(b"BadLink()")[:4])
            and tx["storageBeforeAndAfter"] == failed[0]["storageBeforeAndAfter"]
            and tx["status"] == 0
            and tx["logs"] == []
            and tx["acceptedHeight"] == pub["acceptedHeight"]
            and retained(work, tx) == advance_bytes(folder, entry),
            "wrong replacement outcome",
        )
    check(pub["sha256"] == failed[-1]["sha256"], "not a duplicate")
    return {
        k: report[k]
        for k in [
            "receipts",
            "acceptedEpoch",
            "setup",
            "preparations",
            "publication",
            "success",
            "refused",
            "choices",
        ]
    }


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("work", type=Path)
    args.add_argument("reference", type=Path)
    options = args.parse_args()
    print(json.dumps(audit(options.work, options.reference), sort_keys=True, indent=2))
