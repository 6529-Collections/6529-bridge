"""Isolate the cost of recomputing each permutation after removing per-key writes."""

import argparse
import os
from pathlib import Path

from reader.codec import check
from research.r20_turn64.__main__ import save
from research.r20_turn64.source import load

from .adapter import adapter
from .build import build, dependencies, v25
from .compare import summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("turn64", type=Path)
    cli.add_argument("work", type=Path)
    args = cli.parse_args()
    work = args.work.resolve()
    check(
        not work.is_relative_to(v25.ROOT)
        and not work.is_relative_to(args.turn64.resolve()),
        "outside inputs",
    )
    dependencies()
    v25.reserve(work.parent)
    work.mkdir()
    tmp = work / "tmp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp))
    _, session = adapter(work)
    data = load(args.turn64)
    results = []
    report = {}
    for cached in (False, True):
        label = "cached" if cached else "repeat"
        out = build(work / label, data.pin, cached=cached)
        current = session.run(data, out, True, 16)
        save(work / (label + ".json"), current)
        results.append(current)
        report[label] = summary(current)
    one, two = results
    for field in ("history", "eligibility"):
        check(one[field] == two[field], "different support")
    profile = []
    for a, b in zip(one["receipts"][4:], two["receipts"][4:], strict=True):
        for k in ("calldata", "seat", "accepted", "refused", "action"):
            check(a[k] == b[k], "different receipt")
        if a["accepted"] and a["action"].endswith(".advance"):
            profile.append([a["gas"], b["gas"]])
    check(len(profile) == 23, "missing calls")
    report["updates"] = profile
    digest = save(work / "summary.json", report)
    print("comparison", digest, flush=True)
    check(
        digest == "dc342b55d2fcb1cedd0edb6aca5499212c137e764c67cf499faf2a132f4844b0",
        "unexpected profile digest",
    )


if __name__ == "__main__":
    main()
