"""Build both local contracts and compare them on a pinned month or year archive."""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.long_link.archive import Archive, HORIZONS, PINS, bootstrap
from research.long_link.build import ROOT

from . import build
from .run import compare, exercise


def summarize(report, calls):
    rows = report["rows"]
    growth = [[r["epoch"], r["size"], r["gas"], r["new"], r["changed"]] for r in rows]
    logs = json.dumps([r["logs"] for r in rows], sort_keys=True).encode()
    return {
        "stats": report["stats"],
        "callsSha256": sha256(calls.read_bytes()).hexdigest(),
        "logsSha256": sha256(logs).hexdigest(),
        "midwayRevertGas": report["failed"][0]["gas"],
        "updates": growth,
    }


def annual_case(report, folder, days):
    prefix = f"year-{days}"
    case = summarize(report, folder / (prefix + "-calls.json"))
    updates = case.pop("updates")
    check(len(updates) == days + 1 and case["stats"]["publishes"] == 1, "missing preparation or extra publication")
    check(report["rows"][-1]["accepted"] == days * 288 and
          all(r["accepted"] == 0 for r in report["rows"][:-1]), "wrong annual publication")
    case.update(
        controlsSha256=sha256((folder / (prefix + "-controls.json")).read_bytes()).hexdigest(),
        updatesSha256=sha256(json.dumps(updates, separators=(",", ":")).encode()).hexdigest(),
        samples=[updates[i] for i in (0, 1, 2, 16, 17, 29, days - 1, days)],
        finalHeight=days * 288,
    )
    return case


def annual(work, source):
    summary = {"archive": list(PINS["year"])}
    prior = {}
    for days in HORIZONS["year"]:
        pair = {}
        results = {}
        for name in ("marker", "slim"):
            report = exercise(source, work / name, name == "slim", False, days)
            prefix = [row["calldata"] for row in report["rows"][:365]]
            if name in prior:
                check(prefix == prior[name], "annual routes disagree before the first endpoint")
            prior[name] = prefix
            results[name] = report
            pair[name] = annual_case(report, work / name, days)
        compare(results["marker"], results["slim"])
        summary[str(days)] = pair
    return summary


def monthly(work, source):
    summary = {}
    for interrupt, label in ((False, "month"), (True, "interruption")):
        case = {}
        original = exercise(source, work / "marker", False, interrupt)
        slim = exercise(source, work / "slim", True, interrupt)
        compare(original, slim)
        for name, report in (("marker", original), ("slim", slim)):
            calls = work / name / (label + "-calls.json")
            case[name] = summarize(report, calls)
        summary[label] = case
    return summary


def run(work, start, month=None, year=None):
    check(not work.is_symlink(), "expected a fresh directory")
    work = work.resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "use a fresh directory outside the checkout")
    check((month is None) != (year is None), "choose one archive")
    archive = year if year is not None else month
    for path in (start, archive):
        check(not work.is_relative_to(path.resolve()), "do not write into an archive")
    source = Archive(bootstrap(start), archive, "year" if year is not None else "month")
    work.mkdir(mode=0o700)
    build.pair(work)
    summary = annual(work, source) if year is not None else monthly(work, source)
    path = work / "summary.json"
    path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    name = "annual.json" if year is not None else "monthly.json"
    expected = json.loads(Path(__file__).with_name(name).read_bytes())
    check(summary == expected, "measurement or fixture drift")
    print("Verified daily calls, costs, storage, events and both endpoints.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--start", type=Path, required=True)
    archive = parser.add_mutually_exclusive_group(required=True)
    archive.add_argument("--month", type=Path)
    archive.add_argument("--year", type=Path)
    args = parser.parse_args()
    try:
        run(args.work, args.start, args.month, args.year)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
