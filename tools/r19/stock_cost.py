"""Offline annual costs for the experimental 30-second ClockLink schedule.

Use integer wei, microseconds and whole gas. Without stock receipts every gas
rate is an explicitly labelled 300-second proxy. No RPC, settlement or forecast.
"""

import argparse
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path

from .annual_cost import CROSS, FUND, INTERVALS, PREPARATION, PRICES, SAME, WITHDRAW, YEAR, ceil_div
from .delivery_budget import BASE
from .settlement_window import report

EPOCH = 240
DAY = 86400
PER_DAY = DAY // EPOCH
LAST = PER_DAY - 3
US = 1_000_000
STOCK_START = "0xccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427"
CLAIMS = {"wallet_tdh": 107779, "nic": 73401, "rep_vector": 71808}


@dataclass(frozen=True)
class Policy:
    generation_ms: int = 1000
    transport_s: int = 12
    inclusion_s: int = 48
    app_s: int = 60
    lifetime_s: int = 1800
    preparation_wei: int = PREPARATION
    compute_wei_per_hour: int = 0
    routine_wei: int = 40 * 10**15
    roster_wei: int = 49 * 10**15

    def __post_init__(self):
        if any(type(v) is not int or v < 0 for v in vars(self).values()):
            raise ValueError("expected unsigned policy inputs")

    def compute(self, build_us):
        return ceil_div(build_us * self.compute_wei_per_hour, 3600 * US)


def _uint(n):
    if type(n) is not int or n < 0:
        raise ValueError("invalid unsigned value")
    return n


def _average(values):
    return ceil_div(sum(values), len(values))


def _mean(samples, fallback, policy):
    if not samples:
        return dict(origin="300s proxy", observations=0, gas=fallback.direct,
                    size=fallback.calldata, duplicate_gas=fallback.stale,
                    generation_us=policy.generation_ms * 1000)
    # Keep each class separate. Multi-link evidence is never one routine update.
    floor = _average([21000 + 10 * (r["size"] + 3 * r["nonzero"]) for r in samples])
    return dict(origin="30s local", observations=len(samples),
                gas=_average([r["gas"] for r in samples]), size=_average([r["size"] for r in samples]),
                duplicate_gas=max(floor, fallback.stale), direct_data_floor=floor,
                generation_us=_average([math.ceil(r["buildMs"] * 1000) for r in samples]))


def rates(policy, report_data=None):
    regular, rollover, combined = [], [], []
    deployment, first = 11_179_282, 8_072_057
    evidence = {"origin": "300s proxy"}
    if report_data is not None:
        data = report_data
        if _uint(data["slotMs"]) != 30_000:
            raise ValueError("requires the 30-second profile")
        rows = data["receipts"]
        if (len(rows) < 3 or [r["action"] for r in rows[:2]] != ["state-reader", "verifier"]
                or len({r["tx"] for r in rows}) != len(rows)
                or sum(_uint(r["gas"]) for r in rows) != data["totalGas"]
                or sum(_uint(r["size"]) for r in rows) != data["totalSize"]
                or any(not r["gas"] or not r["size"] or _uint(r["nonzero"]) > r["size"] for r in rows)):
            raise ValueError("invalid deployments or receipt totals")
        deployment = sum(r["gas"] for r in rows[:2])
        first = rows[2]["gas"]
        previous, epoch, installed = _uint(rows[2]["start"]), 0, set()
        for i, row in enumerate(rows[2:]):
            links = row["links"]
            if (row["action"] != "advance" or _uint(row["start"]) != previous or _uint(row["end"]) <= previous
                    or not links or links != sorted(set(links)) or links[0] <= epoch
                    or any(not 2 <= _uint(e) < 18 * PER_DAY or e % PER_DAY > LAST for e in links)
                    or row["end"] > links[-1] * 8
                    or type(row["buildMs"]) not in (int, float)
                    or not math.isfinite(row["buildMs"]) or row["buildMs"] < 0):
                raise ValueError("invalid advance sequence")
            # Builder.make installs both the target and terminal signature
            # day's lists once. Authorizing a future root need not load it yet.
            needed = {day for e in links for day in (e // PER_DAY, (e + 3) // PER_DAY)}
            if len(links) > 1:
                combined.append(dict(links=links, gas=row["gas"], size=row["size"]))
            elif i:
                (rollover if needed - installed else regular).append(row)
            installed.update(needed)
            previous, epoch = row["end"], links[-1]
        evidence = dict(origin="30s local", source=data["source"], bootstrap=data["bootstrap"],
                        anchor_height=rows[2]["start"], first_links=rows[2]["links"],
                        last_height=previous, combined=combined)
    return dict(setup=dict(**evidence, deployment=deployment, initial_sync=first),
                routine=_mean(regular, SAME, policy), roster=_mean(rollover, CROSS, policy))


def availability(walk):
    """Summarize a full compact_walk report independently from steady-state pricing."""
    epochs = walk["epochs"]
    if (walk["slotMs"] != 30_000 or walk["startHash"] != STOCK_START or walk["mode"] != "all"
            or epochs != sorted(set(epochs)) or any(_uint(e) % PER_DAY > LAST for e in epochs)
            or epochs != [row["epoch"] for row in walk["steps"]] or len(epochs) != walk["stepCount"]
            or not set(epochs) <= set(walk["eligibleEpochs"])
            or walk["records"] != walk["eligible"] + walk["refused"]):
        raise ValueError("requires a full stock walk")
    return dict(source=walk["source"], native_records=walk["records"], refused=walk["refused"],
                reasons=walk["reasons"], missing_records=len(walk["missingRecords"]),
                reachable=len(epochs), handovers=walk["handoverCount"],
                longest_observed_gap_s=max(((b-a)*EPOCH for a, b in zip(epochs, epochs[1:])), default=None),
                end_epoch=walk["endEpoch"], blocked=walk["firstUnsupported"] is not None)


def delays():
    directory = BASE / "settlement"
    info = report(directory)
    if not info["finished"] or info["confirmed"] != 120 or info["pending"] or info["changed"]:
        raise ValueError("incomplete Sepolia sensitivity sample")
    return [math.ceil(json.loads(line)["age"] * US)
            for line in (directory / "confirmed.jsonl").read_bytes().splitlines()]


def lag(policy, rate, polls):
    arrival = (3 * EPOCH + policy.transport_s + policy.inclusion_s) * US + rate["generation_us"]
    use = sorted(arrival + p + policy.app_s * US for p in polls)
    return dict(native_finality_s=2 * EPOCH, additional_evidence_s=EPOCH,
                generation_us=rate["generation_us"], inclusion_age_us=arrival,
                app_ready_p95_us=use[ceil_div(95 * len(use), 100) - 1],
                usable=sum(age <= policy.lifetime_s * US for age in use), samples=len(use))


def schedule(minutes):
    """Phase each day at yesterday's last eligible checkpoint (epoch -3)."""
    if type(minutes) is not int or minutes not in INTERVALS:
        raise ValueError("unsupported cadence")
    due = range(minutes * 60, DAY + 1, minutes * 60)
    targets = sorted({max(0, ceil_div(t, EPOCH) - 3) for t in due})
    prior = [-3] + targets[:-1]
    return dict(minutes=minutes, calls=len(targets), routine=len(targets)-1, roster=1,
                max_gap_s=max((e - p) * EPOCH for e, p in zip(targets, prior)),
                max_rounding_s=max((e + 3) * EPOCH - t for t, e in zip(due, targets)))


def economics(profile, policy, price, losses):
    if not _uint(price):
        raise ValueError("positive wei per gas required")
    attempts = 1 + _uint(losses)
    result = {}
    for kind, proxy in (("routine", SAME), ("roster", CROSS)):
        rate = profile[kind]
        credit = policy.routine_wei if kind == "routine" else policy.roster_wei
        wrapper = proxy.paid - proxy.direct
        gas = rate["gas"] + wrapper + WITHDRAW + losses * rate["duplicate_gas"]
        compute = attempts * policy.compute(rate["generation_us"])
        preparation = attempts * policy.preparation_wei
        cost = gas * price + compute + preparation
        result[kind] = dict(credit_wei=credit, direct_gas=rate["gas"], wrapper_gas=wrapper,
                            withdrawal_gas=WITHDRAW, loss_gas=losses * rate["duplicate_gas"],
                            compute_wei=compute, prep_wei=preparation, cost_wei=cost,
                            break_even_price_wei=(credit - compute - preparation) // gas
                            if credit >= compute + preparation else None)
    return result


def annual(minutes, profile, policy, price, losses):
    plan = schedule(minutes)
    rates_by_kind = economics(profile, policy, price, losses)
    payouts = costs = direct = deficit = short = prepare = compute = 0
    for kind, row in rates_by_kind.items():
        count = plan[kind] * YEAR
        payouts += count * row["credit_wei"]
        costs += count * row["cost_wei"]
        prepare += count * row["prep_wei"]
        compute += count * row["compute_wei"]
        direct += count * row["direct_gas"] * price
        short += count * int(row["cost_wei"] > row["credit_wei"])
        deficit += count * max(0, row["cost_wei"] - row["credit_wei"])
    updates = plan["calls"] * YEAR
    return dict(minutes=minutes, updates=updates, direct_gas_wei=direct,
                operator_preparation_wei=prepare, operator_compute_wei=compute,
                operator_gas_wei=costs - prepare - compute,
                one_claim_per_update_wei={name: updates * gas * price for name, gas in CLAIMS.items()},
                sponsor_credits_wei=payouts, operator_cost_wei=costs, operator_net_wei=payouts - costs,
                short_updates=short, uncovered_wei=deficit)


def study(policy, report_data=None, walk=None, prices=PRICES, losses=(0, 1)):
    profile = rates(policy, report_data)
    polls = delays()
    roster = profile["roster"]
    output = dict(profile=profile, inputs=asdict(policy), schedule=[schedule(m) for m in INTERVALS],
                  lag={k: lag(policy, profile[k], polls) for k in ("routine", "roster")},
                  claim_gas=CLAIMS, prices=[])
    if walk is not None:
        if report_data and walk["source"] != report_data["source"]:
            raise ValueError("different named source")
        output["availability"] = availability(walk)
    for price in prices:
        cases = []
        for lost in losses:
            cases.append(dict(losses=lost, unit=economics(profile, policy, price, lost),
                              annual=[annual(m, profile, policy, price, lost) for m in INTERVALS]))
        per_link = roster["gas"] * price + policy.preparation_wei + policy.compute(roster["generation_us"])
        output["prices"].append(dict(
            wei_per_gas=price, cases=cases, first_deposit_wei=FUND * price,
            setup_wei=(profile["setup"]["deployment"] + profile["setup"]["initial_sync"]) * price,
            claim_wei={name: gas * price for name, gas in CLAIMS.items()},
            recovery=[dict(days=d, calls=d, gas=d * roster["gas"], size=d * roster["size"],
                           generation_us=d * roster["generation_us"], outlay_wei=d * per_link)
                      for d in (1, 30, 365)]))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipts", type=Path, help="30-second compact_cost report")
    parser.add_argument("--walk", type=Path, help="30-second compact_walk report in all mode")
    parser.add_argument("--price-wei", type=int, action="append")
    parser.add_argument("--losses", type=int, action="append")
    for field, default in asdict(Policy()).items():
        parser.add_argument("--" + field.replace("_", "-"), type=int, default=default)
    args = parser.parse_args()
    policy = Policy(**{field: getattr(args, field) for field in vars(Policy())})
    receipts = json.loads(args.receipts.read_bytes()) if args.receipts else None
    walk = json.loads(args.walk.read_bytes()) if args.walk else None
    print(json.dumps(study(policy, receipts, walk, args.price_wei or PRICES, args.losses or (0, 1)), indent=2))
