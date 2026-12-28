"""Repack the closed proofclock reference and compare every post-fix day-zero decision."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.delay_windows.archive import load
from research.delay_windows.policies import DELAYED, candidates
from research.stock_index import Index
from research.stock_index.prefix import repack

from . import assess, plan, proofclock, terminal
from .reader import records, rosters, verified_row


def frame(data):
    return len(data).to_bytes(8, "big") + data


def packed_metadata(source, directory, index, original):
    """Use the annual record and roster framing. Deliberately append an unsealed tail."""
    (directory / "rows").mkdir()
    (directory / "rosters").mkdir()
    log = (source / "records.jsonl").read_bytes()
    packed = b"".join(
        frame((source / "records" / f"{epoch}.bin").read_bytes())
        for epoch in original.records
    )
    (directory / "rows/records.jsonl").write_bytes(log + b"unsealed\n")
    (directory / "records.bin").write_bytes(packed + b"unsealed")
    roster_hash = sha256()
    for day, roster in original.lists.items():
        data = json.dumps(roster, sort_keys=True).encode()
        roster_hash.update(day.to_bytes(4, "big") + frame(data))
        (directory / "rosters" / f"{day}.json").write_bytes(data)
    last = original.records[max(original.records)]
    tip = dict(
        index.tip,
        recordCount=len(original.records),
        recordListSha256=sha256(log).hexdigest(),
        recordsSha256=sha256(packed).hexdigest(),
        rosterCount=len(original.lists),
        rostersSha256=roster_hash.hexdigest(),
        finalizedHeight=last["height"],
        finalizedEpoch=last["epoch"],
        finalizedRoot=last["root"],
        recordSha256=last["recordSha256"],
    )
    check(rosters(directory, tip) == original.lists, "different lists")
    # This is a format test. Preserve the independent signed index and its tip.
    from types import SimpleNamespace

    view = SimpleNamespace(height=index.height, slot=index.slot, tip=tip)
    check(records(directory, view) == original.records, "different observations")


def verify(prefix, directory):
    check(
        not directory.is_symlink()
        and not directory.exists()
        and not directory.resolve().is_relative_to(prefix.resolve())
        and not directory.resolve().is_relative_to(Path(__file__).resolve().parents[2]),
        "choose fresh work outside",
    )
    source = proofclock(prefix)
    _, pins = repack(prefix, directory)
    idx = Index.open(directory, pins[-1], earlier=pins[:-1])
    packed_metadata(prefix / "evidence", directory, idx, source)
    for height in range(1, idx.height + 1):
        verified_row(idx, height, source.row(height))
    expected = {r["epoch"]: r for r in candidates(load(prefix), DELAYED)}
    reasons = Counter()
    for e in range(330, 360):
        if e not in source.records:
            continue
        row = assess(source, source.records[e], 20746)
        reasons[row["result"]] += 1
        check(row["result"] == expected[e]["result"], "different decision")
        if row["result"] == "eligible":
            for key in (
                "targetEpoch",
                "support",
                "weight",
                "frames",
                "supportSlot",
                "immediatelySuperseded",
            ):
                check(row[key] == expected[e][key], "different " + key)
    route = plan(source, 1)
    (item,) = route["handover"]
    check(
        (item["epoch"], item["targetEpoch"], item["supportEpoch"]) == (331, 334, 336)
        and item["boundaries"] == [2341, 2349, 2356]
        and [x["weight"] for x in item["steps"]] == [4, 5],
        "wrong delayed handover",
    )
    chosen = terminal(source, route)
    check(
        chosen["epoch"] == terminal(source, route, height=2531)["epoch"] == 362
        and terminal(source, route, epoch=362)["height"] == chosen["height"] == 2531,
        "wrong final choice",
    )
    check(
        plan(source, 2)["stop"] == {"day": 20747, "reason": "missing-finalized-record"},
        "missing day accepted",
    )
    print(
        json.dumps(
            {
                "rows": idx.height,
                "records": len(source.records),
                "rosters": len(source.lists),
                "choices": reasons,
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    verify(args.prefix, args.work)
