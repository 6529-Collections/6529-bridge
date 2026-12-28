"""Build the three local comparisons from an independently pinned closed month."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.long_link.archive import Archive, PINS, bootstrap
from research.long_link.build import ROOT

from .build import build
from .run import run


def common(rows, others):
    for a, b in zip(rows, others, strict=True):
        for key in ("action", "sender", "calldata", "size", "epoch", "old", "selected", "accepted", "root",
                    "weights", "masks", "logs", "preview", "new", "changed", "cleared"):
            check(a[key] == b[key], "different " + key)


def compare(reports):
    slim, rebuild, reuse = (reports[name]["rows"] for name in ("slim", "rebuild", "reuse"))
    check(len(slim) == len(rebuild) == 55 and len(reuse) == 33, "different recovery length")
    common(slim, rebuild)
    common(rebuild[:31] + rebuild[-1:], reuse[:31] + reuse[-1:])
    for orig, repeated in zip(rebuild[7:30], rebuild[31:-1], strict=True):
        for k in ("epoch", "weights", "selected", "masks"):
            check(orig[k] == repeated[k], "different result after day seven")
    for report in reports.values():
        rows = report["rows"]
        endpoints = [r["accepted"] for r in rows if r["action"] == "advance"]
        check(endpoints == [2016, 8640], "unexpected publication")
        check([t["calldata"] for t in report["losses"]] ==
              [t["calldata"] for t in reports["slim"]["losses"]], "different competing transactions")
    check(reuse[-2]["action"] == "reuse" and reuse[-2]["changed"] == 23, "different suffix")


def stats(rows):
    totals = {"count": len(rows)}
    for key in ("gas", "size", "new", "cleared", "changed"):
        if key in rows[0]:
            totals[key] = sum(r[key] for r in rows)
    return totals


def digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def summarize(report):
    rows = report["rows"]
    receipt = report["deployments"] + rows + report["losses"] + report["controls"]
    return {
        "runtime": report["runtime"],
        "day7": rows[30]["root"],
        "day30": rows[-1]["root"],
        "deployment": [[r["action"], r["size"], r["gas"]] for r in report["deployments"]],
        "setup": stats(report["deployments"]),
        "successful": stats(rows),
        "first30": stats(rows[:30]),
        "day7Publication": stats(rows[30:31]),
        "restore": stats(rows[31:-1]),
        "day30Publication": stats(rows[-1:]),
        "peak": max(r["gas"] for r in rows),
        "losses": [[r["gas"], r["size"]] for r in report["losses"]],
        "controls": [[r["action"], r["gas"], r["size"]] for r in report["controls"]],
        "rejections": report["rejections"],
        "logsSha256": digest([r["logs"] for r in rows]),
        "receiptsSha256": digest([[r["sender"], r["calldata"], r["size"], r["gas"]]
                                   for r in sorted(receipt, key=lambda r: r["number"])]),
    }


def summarize_all(reports):
    compare(reports)
    path = reports["reuse"]["rows"][-2]
    return {
        "archive": list(PINS["month"]),
        "witnessKeccak": path["witnessHash"],
        "witnessBytes": path["witnessBytes"],
        "reports": {name: summarize(report) for name, report in reports.items()},
    }


def experiment(work, start, month):
    check(not work.is_symlink(), "expected a fresh directory")
    work = work.resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "use a fresh directory outside the checkout")
    for directory in (start, month):
        check(not work.is_relative_to(directory.resolve()), "do not write into an archive")
    source = Archive(bootstrap(start), month, "month")
    work.mkdir(mode=0o700)
    build(work)
    reports = {kind: run(source, work / ("slim" if kind == "slim" else "variant"), kind)
               for kind in ("slim", "rebuild", "reuse")}
    summary = summarize_all(reports)
    (work / "summary.json").write_bytes((json.dumps(summary, indent=2) + "\n").encode())
    expected = json.loads(Path(__file__).with_name("expected.json").read_bytes())
    check(summary == expected, "measurement or archive changed")
    print("Verified both published roots, private scope changes, controls, receipts and gas charges.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--start", type=Path, required=True)
    parser.add_argument("--month", type=Path, required=True)
    args = parser.parse_args()
    try:
        experiment(args.work, args.start, args.month)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
