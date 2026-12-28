"""Compare two fresh local chains built against exactly one sealed experiment."""

import argparse
import json
import os
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.r20.day_one import totals
from research.r20_medium.build import ROOT, fingerprint, reserve

from .build import build, dependencies
from .replay import compare, run
from .source import load, pins

SUMMARY = "7909f7bae0c93039b7766fc0d489a901370c1b88568d3189bf294e35248815a1"


def compact(result):
    ok = [x for x in result["receipts"] if x["accepted"]]
    no = [x for x in result["receipts"] if not x["accepted"]]
    common = result["deploy"]["count"] + result["prefix"]["count"]
    return {
        "success": totals(ok),
        "refusals": totals(no),
        "chargeByType": result["charges"],
        "maxGas": max(r["gas"] for r in ok),
        "maxInput": max(r["size"] for r in ok),
        "crossings": result["legs"],
        "charges": [
            [r["action"], r["seat"], r["refused"], r["gas"], r["size"]]
            for r in result["receipts"][common:]
        ],
    }


def save(path, result):
    data = (json.dumps(result, indent=2) + "\n").encode()
    with path.open("xb") as f:
        f.write(data)
    return sha256(data).hexdigest()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("work", type=Path)
    opt = cli.parse_args()
    work = opt.work.resolve()
    reserve(work.parent)
    check(
        not work.is_relative_to(ROOT) and not work.is_relative_to(opt.source.resolve()),
        "outside source",
    )
    work.mkdir()
    tmp = work / "temp"
    tmp.mkdir()
    os.environ.update(TEMP=str(tmp), TMP=str(tmp))
    dependencies()
    loaded = load(opt.source)
    print("verified", loaded.pin.hex(), len(loaded.frames), loaded.plans, flush=True)
    out = build(work / "lab", loaded.pin)
    details = {
        "pins": pins(),
        "templates": fingerprint(out),
        "plans": loaded.plans,
        "runs": {},
    }
    for offset in (8, 16):
        runs = []
        for use in (False, True):
            label = ("reuse" if use else "full") + "-" + str(offset)
            print("starting", label, flush=True)
            case = run(loaded, out, use, offset)
            save(work / (label + ".json"), case)
            runs.append(case)
        a, b = runs
        savings = compare(a, b)
        entry = {
            "runtime": a["runtime"],
            "setup": a["deploy"],
            "commonPrefix": a["prefix"],
            "full": compact(a),
            "reuse": compact(b),
            "historyHash": sha256(
                json.dumps(a["history"], sort_keys=True).encode()
            ).hexdigest(),
            "selected": a["history"][-4:],
            "eligibility": a["eligibility"][-4:],
            "saved": savings,
        }
        details["runs"][str(offset)] = entry
        print(offset, savings, flush=True)
    digest = save(work / "summary.json", details)
    print("summary", digest, flush=True)
    check(digest == SUMMARY, "changed transcript")


if __name__ == "__main__":
    main()
