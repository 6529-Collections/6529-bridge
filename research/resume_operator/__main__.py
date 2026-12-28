"""Rehearse a proof-source outage and operator handoff with isolated local processes."""

import argparse
import json
from pathlib import Path

from reader.codec import check
from research.long_link.build import ROOT

from .evidence import summarize
from .lab import rehearse


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    for name in ("start", "original", "year", "packed"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--days", nargs="+", type=int, choices=(30, 365), default=[30])
    parser.add_argument("--idle-ms", type=int, default=250)
    args = parser.parse_args()
    work = args.work.resolve()
    check(
        not work.exists() and not work.is_relative_to(ROOT),
        "fresh private directory required",
    )
    check(
        1 <= args.idle_ms <= 60000 and len(set(args.days)) == len(args.days),
        "invalid rehearsal parameters",
    )
    work.mkdir(parents=True)
    summaries = []
    for target in args.days:
        report = rehearse(
            args.start,
            args.original,
            args.year,
            args.packed,
            work,
            target,
            args.idle_ms,
        )
        (work / f"run-{target}.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        item = summarize(report)
        print(
            f"Day {target} reached {item['root']}, {item['excludingDeployment']['gas']:,} gas including refusals",
            flush=True,
        )
        summaries.append(item)
    (work / "results.json").write_text(
        json.dumps(summaries, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
