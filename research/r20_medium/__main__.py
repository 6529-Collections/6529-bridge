"""Pinned V25 medium trial and the two sealed Rule 20 controls."""

import argparse
import json
import os
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.r20.day_one import totals
from research.r20_native import turn
from research.r20_reuse import outbound
from research.r20_reuse.membership import inspect_change

from .build import ROOT, build, dependencies, fingerprint, reserve
from .replay import replay
from .source import load

CLOSED = "7c688dae1254d6c96d43bc6c3341d87e2d73126db10a67df59e2844b9bb67733"
BLOCKS = "f53890dd5e9c427aed6fd4645892ce71e4ea72bfc1043ef2fa809013717328f4"


EXPECTED = {
    "04": "c3e93fcfa6d93c0393f56eb16db3721e9ac2ac4a5a70a7419cf2d47aa03aa920",
    "action-c": "3deb048399457b4768edabe26e3391bcd736f14ba8a2613b50d08164e9e9c821",
    "turn-d": "5a50fbd1a8c338c682afa0af7e9a5021681ac5f2e6f738360de318f9613c76ae",
}


def run(mode, directory, dest, companion):
    dest = dest.resolve()
    reserve(dest.parent)
    dependencies()
    check(
        not dest.exists()
        and not dest.is_relative_to(ROOT)
        and not dest.is_relative_to(directory.resolve()),
        "need new external destination",
    )
    dest.mkdir()
    tmp = dest / "temp"
    tmp.mkdir()
    os.environ.update(TEMP=str(tmp), TMP=str(tmp))
    if mode == "04":
        check(companion is not None, "expected h279 companion")
        loaded = load(directory, companion)
    elif mode == "action-c":
        loaded, _ = outbound.load(directory)
    else:
        check(mode == "turn-d", "unsupported input")
        loaded = turn.load(directory, turn.PROFILE, CLOSED, BLOCKS, turn.PIN)
        inspect_change(loaded[3])
    print("validated", mode, loaded[1].hex(), flush=True)
    out = build(dest / "lab", loaded[1])
    reserve(dest)
    log = replay(loaded, out)
    receipts = log["receipts"]
    summary = {
        "profile": mode,
        "bootstrap": log["pin"],
        "build": fingerprint(out),
        "runtime": log["runtime"],
        "deployments": log["setup"],
        "accepted": totals([x for x in receipts if x["accepted"]]),
        "rejected": totals([x for x in receipts if not x["accepted"]]),
        "selected": log["history"][-1],
        "historySha256": sha256(
            json.dumps(log["history"], sort_keys=True).encode()
        ).hexdigest(),
        "operations": [
            [r["action"], r["seat"], r["refused"], r["gas"], r["size"]]
            for r in receipts[4:]
        ],
    }
    (dest / "receipts.json").write_bytes(json.dumps(log, indent=2).encode())
    data = (json.dumps(summary, indent=2) + "\n").encode()
    (dest / "summary.json").write_bytes(data)
    check(sha256(data).hexdigest() == EXPECTED[mode], "different result")
    print(
        mode,
        summary["accepted"],
        summary["rejected"],
        sha256(data).hexdigest(),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["04", "action-c", "turn-d"])
    parser.add_argument("source", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--companion", type=Path)
    args = parser.parse_args()
    run(args.mode, args.source, args.work, args.companion)
