"""Compare one-off and scheduled read service using measured delivery costs.

This is a sensitivity analysis, not a clock policy. It combines a fixed
164-second pilot inclusion age, a separate sample of Sepolia blocks and
local gas for earlier-rule test proofs. It never submits a transaction.
"""

import argparse
import json
import math
from pathlib import Path
from statistics import median

from .proof_size import amsterdam_floor
from .settlement_window import report

BASE = Path(__file__).resolve().parents[2] / "fixtures/r19"
BLOCK_PERIOD = 8 * 8 * 30
DEV_PERIOD = 8 * 8 * 300
DAY = 86400
SERIES = {"daily": (20749, 1), "tdh": (94, 8), "tdh-native": (168, 8),
          "nic": (194, 8), "nic-native": (194, 8)}


def projection(ages, *, at_inclusion, lifetime, reserve, period, gas):
    """Use the inclusive test expiry. No assumed benefit from late reads."""
    if (not ages or not all(type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in ages)
            or not all(type(v) is int and v >= 0 for v in (at_inclusion, lifetime, reserve, period, gas))
            or not period or not gas):
        raise ValueError("incomplete service inputs")
    slack = [lifetime - at_inclusion - a - reserve for a in ages]
    usable = sum(s >= 0 for s in slack)
    # Sum of usable interval lengths is an upper bound on the union.
    # The calculation deliberately ignores supersession and late hash rechecks.
    seconds = sum(max(0, s) for s in slack)
    return dict(sampled=len(slack), eligible=usable, late=len(slack) - usable,
                gas_per_day=math.ceil(DAY * gas / period),
                gas_per_eligible=math.ceil(gas * len(slack) / usable) if usable else None,
                upper_coverage_pct=round(100 * min(1, seconds / (period * len(slack))), 2),
                lifetime_to_span_period_s=math.ceil(at_inclusion + max(ages) + reserve + period))


def measurements(rows):
    if not isinstance(rows, list) or len(rows) != 8:
        raise ValueError("expected eight samples")
    for row in rows:
        if (not isinstance(row, dict) or
                set(row) != {"number", "gas", "bytes", "elapsed_us", "after_signing_us"} or
                not all(type(v) is int and v > 0 for v in row.values()) or
                row["after_signing_us"] > row["elapsed_us"]):
            raise ValueError("inconsistent local observation")
    numbers = [r["number"] for r in rows]
    if numbers != sorted(set(numbers)):
        raise ValueError("out-of-order observations")
    gas = [r["gas"] for r in rows]
    times = [r["elapsed_us"] / 1_000_000 for r in rows]
    after = [r["after_signing_us"] / 1_000_000 for r in rows]
    floors = [amsterdam_floor(r["bytes"]) for r in rows]
    return dict(total_gas=sum(gas), average_gas=math.ceil(sum(gas) / 8),
                total_bytes=sum(r["bytes"] for r in rows),
                amsterdam_total_floor=sum(floors), amsterdam_mean_floor=math.ceil(sum(floors) / 8),
                median_after_signing_s=round(median(after), 6),
                seconds=[min(times), round(median(times), 6), max(times)])


def local_runs(local):
    if not isinstance(local, dict) or set(local) != set(SERIES):
        raise ValueError("expected five signing runs")
    costs = {}
    for name, (first, gap) in SERIES.items():
        samples = local[name]
        costs[name] = measurements(samples)
        if [r["number"] for r in samples] != [first + i * gap for i in range(8)]:
            raise ValueError("missing local interval")
    return costs


def study():
    directory = BASE / "settlement"
    summary = report(directory)
    if not summary["finished"] or any(summary[k] for k in ("pending", "changed", "unobserved")):
        raise ValueError("requires a complete sample with stable hashes")
    rows = (directory / "confirmed.jsonl").read_bytes().splitlines()
    ages = [json.loads(row)["age"] for row in rows]
    local = json.loads((BASE / "delivery.json").read_bytes())
    costs = local_runs(local)
    cases = []
    for name, period in (("daily", DAY), ("tdh-native", DEV_PERIOD), ("nic-native", BLOCK_PERIOD)):
        for lifetime in (180, 900, 1200, 1800, 3600):
            arguments = dict(at_inclusion=summary["assumed_age_at_inclusion_s"],
                             lifetime=lifetime, reserve=60, period=period)
            local_cost = projection(ages, gas=costs[name]["average_gas"], **arguments)
            amsterdam = projection(ages, gas=costs[name]["amsterdam_mean_floor"], **arguments)
            cases.append(dict(service=name, interval_s=period, lifetime_s=lifetime,
                              amsterdam_floor_per_day=amsterdam["gas_per_day"],
                              amsterdam_floor_per_eligible=amsterdam["gas_per_eligible"], **local_cost))
    return dict(local=costs, budget_examples=cases)


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(study(), indent=2))
