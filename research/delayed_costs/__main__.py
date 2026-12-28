"""Local DelayedClock measurement and funding scenarios. Reads only sealed files."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .inputs import check, closed, fork_totals, load_records, sealed, snapshot
from .model import analyze, PRICES, Terms
from . import rollover, routes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("trial", "records", "paid"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--timeline", type=Path)
    parser.add_argument("--timeline-sha256")
    parser.add_argument("--snapshot-records", type=Path)
    parser.add_argument("--snapshot-records-sha256")
    parser.add_argument("--through-slot", type=int)
    parser.add_argument("--fork-fees", type=Path)
    parser.add_argument("--first-rollover", type=Path, nargs=2, metavar=("NATIVE", "OBSERVED"))
    parser.add_argument("--routes", type=Path)
    for name in ("lifetime-s", "price-wei", "losses"):
        parser.add_argument("--" + name, action="append", type=int)
    for field, value in asdict(Terms()).items():
        parser.add_argument("--" + field.replace("_", "-"), type=int, default=value)
    args = parser.parse_args()
    initial = closed(args.trial, args.records, args.paid)
    data = initial
    stream = (args.timeline, args.timeline_sha256, args.snapshot_records,
              args.snapshot_records_sha256, args.through_slot)
    if any(i is not None for i in stream):
        check(all(stream), "supply both sealed inputs, digests and last slot")
        records = load_records(sealed(args.snapshot_records, args.snapshot_records_sha256), args.through_slot)
        check(all(records.get(e) == r for e, r in initial["records"].items()), "changed native prefix")
        data = snapshot(sealed(args.timeline, args.timeline_sha256), records, args.through_slot)
    terms = Terms(**{field: getattr(args, field) for field in asdict(Terms())})
    scenarios = (args.price_wei or PRICES, args.losses or (0, 1), args.lifetime_s or (1530, 1800, 2700, 3600))
    result = analyze(data, initial["pairs"], terms, *scenarios, initial["cold_extra"])
    result["timeline_sha256"] = args.timeline_sha256
    result["records_sha256"] = args.snapshot_records_sha256
    if args.first_rollover:
        check(args.timeline, "supply the sealed timeline and matching records")
        result["manifest"] = rollover.validate(data, *args.first_rollover, args.snapshot_records_sha256,
                                               args.timeline_sha256)
        result["roster"] = rollover.validate_rosters(data["updates"], args.snapshot_records.parent)
        result["rollover"] = rollover.study(data, terms, result["wrapper_gas_proxy"], *scenarios)
    if args.routes:
        check(args.first_rollover, "routes require the closed first rollover")
        result["routes"] = routes.study(args.routes, data, result["roster"]["prepared"], terms,
                                        result["wrapper_gas_proxy"], *scenarios)
    if args.fork_fees:
        result["closed_ten_fork_only"] = fork_totals(initial, json.loads(args.fork_fees.read_bytes()))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
