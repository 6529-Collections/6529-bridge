"""Measure earlier native facts on the sealed 900-slot sample in a fresh local EVM."""

import argparse
import json
from pathlib import Path
from statistics import median

from research.delay_windows.archive import check
from tools.r19.daily_cost import chain
from tools.r19.delayed import Builder

from .evm import CLOCK_PIN, Trial
from .inputs import DAY, FINALITY, META, extension, fingerprint, sample


def stats(values):
    values = list(values)
    return {"count": len(values), "min": min(values), "median": median(values), "max": max(values)}


def receipt_summary(items):
    # Exclude local wall time, block hashes and transaction IDs. Include order.
    return {
        "gas": stats(item["gas"] for item in items),
        "bytes": stats(item["size"] for item in items),
        "gasTotal": sum(item["gas"] for item in items),
        "orderedSha256": fingerprint([
            [item["calldata"], item.get("resultKeccak"), item["gas"], item["size"]] for item in items
        ]),
    }


def report(details, history, coverage):
    rows = details["facts"]
    epochs = [row["epoch"] for row in rows]
    final_height = details["updates"][-1]["end"]
    possible = [e for e, rec in history.records.items() if rec["seenAtHeight"] <= final_height]
    check(epochs == possible, "eligible durable record missing")
    check(all(row["calls"][FINALITY]["present"] and
              row["calls"][META]["present"] == row["calls"][DAY]["present"] == (row["epoch"] >= 30)
              for row in rows), "presence mismatch")
    unobserved = [e for e in history.records if e not in epochs]
    scope = [e for e in history.records if e <= 105]
    read = [e for e in scope if e in epochs]
    return {
        **coverage, "bootstrap": CLOCK_PIN, "endpointPin": details["endpointPin"],
        "endEpoch": details["updates"][-1]["epoch"], "mode": details["mode"],
        "through105": {"durable": len(scope), "proved": len(read),
                       "finalityWithStockOnly": len(set(read).difference(coverage["stockMissingSelected"]))},
        "proved": len(epochs), "observerBeyondEnd": unobserved,
        "identityObservers": [row["epoch"] for row in rows if row["historyBytes"] == 2],
        "skippedSelected": [row["epoch"] for row in rows if row["slot"] < row["boundarySlot"]],
        "lateObservers": [row["epoch"] for row in rows if row["observerSlot"] % 8],
        "nativeMs": {field: stats(row[field] for row in rows)
                     for field in ("finalityDelayMs", "supportAgeMs", "endAgeMs", "afterObserverMs")},
        "deployments": {item["action"]: item["gas"] for item in details["deployments"]},
        "advances": receipt_summary(details["updates"]),
        "controls": receipt_summary([details["controls"][k] for k in sorted(details["controls"])]),
        "reads": {
            key: {"present": sum(row["calls"][key]["present"] for row in rows),
                  **receipt_summary([row["calls"][key] for row in rows])}
            for key in (FINALITY, META, DAY)
        },
    }


def extend_routes(builder, direct, records, required):
    """Stop at the first eligible endpoint covering the last original observer."""
    previous = max(direct)
    for epoch in records:
        if epoch <= previous:
            continue
        try:
            selected, _, starts, _, _ = builder.plan(epoch)
        except ValueError as exc:
            if str(exc) not in ("skipped selected start", "unsupported realization", "no native endorsement"):
                raise
            continue
        support = starts[-1]["height"]
        check(support >= direct[previous][1], "endpoints out of support order")
        direct[epoch] = (selected["height"], support)
        if selected["height"] >= required:
            return
        previous = epoch
    raise ValueError("later prefix does not cover the last observer")


def run(prefix, openings, extra, artifacts, *, first=False, end=None, later=None, cohort=None):
    history, paths, direct, coverage = sample(prefix, openings, extra)
    target = history
    if later:
        prefix, openings, pin = later
        target = extension(history, prefix, pin)
    if cohort:
        check(later is not None, "a longer cohort needs a later prefix")
        through, larger_export = cohort
        original_paths = paths
        history, paths, direct, coverage = sample(
            prefix, openings, larger_export, extended=target, through=through,
        )
        check(all(paths[h] == values for h, values in original_paths.items()), "different early state paths")
    builder = Builder(prefix / "evidence", openings)
    if first:
        check(end is None, "first available and fixed snapshot are separate measurements")
        if later:
            extend_routes(builder, direct, target.records,
                          max(rec["seenAtHeight"] for rec in history.records.values()))
        candidates = list(direct)
    else:
        end = 107 if end is None else end
        check(end in target.records and end >= 107, "expected an endpoint covering the E89 example")
        check(not later or end > max(history.records), "choose a later checkpoint")
        candidates = [end]
    updates, facts = [], []
    with chain() as rpc:
        trial = Trial(rpc, builder, artifacts, paths)
        todo = iter(history.records.values())
        rec = next(todo)
        for i, epoch in enumerate(candidates):
            update = trial.advance(epoch, 1 - i % 2)
            updates.append(update)
            while rec and rec["seenAtHeight"] <= update["end"]:
                if first:
                    check(not any(h >= rec["seenAtHeight"] for e, (h, _) in direct.items() if e < epoch),
                          "earlier eligible checkpoint overlooked")
                facts.append(trial.prove(rec))
                rec = next(todo, None)
            check(trial.feed.latest() == trial.latest, "historical call changed the verifier")
        controls = trial.controls()
    result = {
        "mode": "first" if first else "snapshot", "endpointPin": target.seal["pin"],
        "deployments": trial.deployments, "updates": updates, "facts": facts, "controls": controls,
    }
    result["summary"] = report(result, history, coverage)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("prefix", "openings", "extra", "artifacts", "output"):
        parser.add_argument(name, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--first", action="store_true", help="read each record at its first eligible endpoint")
    mode.add_argument("--end", type=int, help="one endpoint, default 107")
    parser.add_argument("--later", nargs=3, metavar=("PREFIX", "OPENINGS", "PIN_SHA256"),
                        help="use a later closed history with the identical 900-slot prefix")
    parser.add_argument("--cohort", nargs=2, metavar=("THROUGH", "EXTRA"),
                        help="include later durable records and the matching extended native paths")
    args = parser.parse_args()
    check(not args.output.exists(), "choose a new private output file")
    later = (Path(args.later[0]), Path(args.later[1]), args.later[2]) if args.later else None
    cohort = (int(args.cohort[0]), Path(args.cohort[1])) if args.cohort else None
    result = run(args.prefix, args.openings, args.extra, args.artifacts,
                 first=args.first, end=args.end, later=later, cohort=cohort)
    with args.output.open("x", encoding="utf8") as output:
        json.dump(result, output, indent=2, sort_keys=True)
        output.write("\n")
    print(json.dumps(result["summary"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
