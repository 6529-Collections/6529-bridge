"""Compare one or more fresh reports with the retained measurement digests."""

import argparse
from pathlib import Path

from research.delay_windows.archive import check, read

from .inputs import DAY, FINALITY, META, fingerprint


def stable(value):
    """Leave out transaction IDs, block hashes and local stopwatch readings."""
    if isinstance(value, list):
        return [stable(v) for v in value]
    if isinstance(value, dict):
        return {k: stable(v) for k, v in value.items() if k not in ("tx", "block", "buildMs", "submitMs")}
    return value


def key(report):
    label = f'{report["mode"]}-{report["updates"][-1]["epoch"]}'
    through = report["summary"].get("through")
    return f"{label}-through-{through}" if through else label


def compare(reports, pins):
    claims = {}
    for report in reports:
        name = key(report)
        check(name in pins and fingerprint(stable(report)) == pins[name], "different report " + name)
        for row in report["facts"]:
            check(set(row["calls"]) == {FINALITY, META, DAY}, "missing exact key")
            for k, item in row["calls"].items():
                where = (row["epoch"], k)
                check(claims.setdefault(where, item["resultKeccak"]) == item["resultKeccak"],
                      "different ABI result at a later endpoint")
    return len(claims)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    pins = read(Path(__file__).with_name("reference.json"))
    checks = compare([read(p) for p in args.reports], pins)
    print(f"{len(args.reports)} reports matched, {checks} unique historical results")


if __name__ == "__main__":
    main()
