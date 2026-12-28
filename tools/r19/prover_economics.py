"""Offline sensitivity analysis for scheduled proof and publication offers.

All fees and costs are integer gwei. Times are seconds. No proof verification,
wallet, network, funding or settlement. Each candidate supplies a complete
policy-compliant proof bundle by assumption.
"""

import json
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Supplier:
    name: str
    fixed_cost: int  # Per simulation period, including idle time
    attempt_cost: int
    proof_time: int


@dataclass(frozen=True)
class Standby:
    name: str
    retainer: int  # One successful independent rehearsal per period
    activation_time: int


@dataclass(frozen=True)
class Offer:
    job: str  # Canonical checkpoint ID, independent of proof or sender
    reads: int
    source_age: int
    gas_price: int
    unavailable: tuple[str, ...] = ()
    request_budget: int | None = None  # None selects the scheduled pool


@dataclass(frozen=True)
class Policy:
    period_budget: int
    proof_fee: int
    gas_units: int  # Complete publication, including all required verifiers
    gas_price_cap: int
    inclusion_time: int
    finality_time: int
    ttl: int
    use_time: int = 0  # Time the application needs after finality
    pay_on_usable: bool = False


def _validate(items):
    for item in items:
        for key, value in vars(item).items():
            if key in ("name", "job"):
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(key)
            elif key == "unavailable":
                if not isinstance(value, tuple) or any(type(name) is not str for name in value):
                    raise ValueError(key)
            elif key == "pay_on_usable":
                if type(value) is not bool:
                    raise ValueError(key)
            elif key == "request_budget" and value is None:
                continue
            elif type(value) is not int or value < 0:
                raise ValueError(key)


def simulate(policy, suppliers, offers, *, standby=None):
    """Sequential jobs in one period. All racing suppliers bear the full cost."""
    suppliers, offers = tuple(suppliers), tuple(offers)
    _validate((policy, *suppliers, *offers))
    net = {s.name: -s.fixed_cost for s in suppliers}
    if len(net) != len(suppliers):
        raise ValueError("duplicate supplier")
    if any(set(o.unavailable).difference(net) for o in offers):
        raise ValueError("unknown unavailable supplier")
    remaining = policy.period_budget
    retainer = 0
    if standby is not None:
        _validate((standby,))
        if standby.name not in net or standby.retainer > remaining:
            raise ValueError("unknown or unfunded standby")
        backup = next(s for s in suppliers if s.name == standby.name)
        retainer = standby.retainer
        remaining -= retainer
        net[backup.name] += retainer - backup.attempt_cost
    daily_jobs = {o.job for o in offers if o.request_budget is None}
    offered = set()
    records = []
    publication = credits = reads = scheduled_reads = request_spend = 0
    for offer in offers:
        scheduled = offer.request_budget is None
        budget = remaining if scheduled else offer.request_budget
        record = {"job": offer.job, "scheduled": scheduled, "spend": 0}
        records.append(record)
        if offer.job in offered or (not scheduled and offer.job in daily_jobs):
            record["status"] = "duplicate"
            continue
        offered.add(offer.job)
        gas_cost = policy.gas_units * offer.gas_price
        if offer.gas_price > policy.gas_price_cap:
            record["status"] = "gas_cap"
            continue
        if gas_cost + policy.proof_fee > budget:
            record["status"] = "unfunded"
            continue
        entrants = [s for s in suppliers if s.name not in offer.unavailable
                    and (standby is None or s.name != standby.name)]
        delay = 0
        if not entrants and standby is not None and scheduled and standby.name not in offer.unavailable:
            entrants = [backup]
            delay = standby.activation_time
        if not entrants:
            record["status"] = "no_supply"
            continue
        for supplier in entrants:
            net[supplier.name] -= supplier.attempt_cost
        # Stable input order breaks ties. This models persistent speed advantage.
        winner = min(entrants, key=lambda s: s.proof_time)
        age = offer.source_age + delay + winner.proof_time + policy.inclusion_time
        record.update(supplier=winner.name, activation_time=delay,
                      included_age=age, final_age=age + policy.finality_time)
        if age >= policy.ttl:
            record["status"] = "withheld"
            continue
        if record["final_age"] >= policy.ttl:
            record["status"] = "expired_at_finality"
        elif record["final_age"] + policy.use_time >= policy.ttl:
            record["status"] = "insufficient_time"
        else:
            record["status"] = "fresh"
            reads += offer.reads
            if scheduled:
                scheduled_reads += offer.reads
        # Publication gas is sunk even when the proof fee goes unearned.
        publication += gas_cost
        record["spend"] = gas_cost
        if not policy.pay_on_usable or record["status"] == "fresh":
            record["payee"] = winner.name
            net[winner.name] += policy.proof_fee
            credits += policy.proof_fee
            record["spend"] += policy.proof_fee
        if scheduled:
            remaining -= record["spend"]
        else:
            request_spend += record["spend"]

    spend = policy.period_budget - remaining
    deficit = sum(max(0, -balance) for balance in net.values())
    return {
        "jobs": records,
        "proof_credits": credits,
        "publication_cost": publication,
        "standby_credit": retainer,
        "sponsor_spend": spend,
        "request_spend": request_spend,
        "remaining": remaining,
        "supplier_net": net,
        "uncovered_supplier_cost": deficit,
        "fresh_reads": reads,
        "scheduled_reads": scheduled_reads,
        "sponsor_recovery_per_read": (
            (spend + scheduled_reads - 1) // scheduled_reads if scheduled_reads else None
        ),
    }


def scenarios():
    """Round synthetic inputs for sensitivity checks, never default protocol settings."""
    policy = Policy(
        period_budget=300_000_000, proof_fee=4_000_000,
        gas_units=6_000_000, gas_price_cap=50,
        inclusion_time=12, finality_time=780, ttl=1200,
    )
    first = Supplier("A", 1_000_000, 2_000_000, 90)
    second = Supplier("B", 1_000_000, 2_000_000, 120)
    offer = Offer("day-1", reads=100, source_age=15, gas_price=10)
    days = [offer, replace(offer, job="day-2"), replace(offer, job="day-3")]
    standby = Standby("B", retainer=3_000_000, activation_time=60)
    pair = [first, second]
    outage = [days[0], replace(days[1], unavailable=("A",)), days[2]]
    tight = replace(policy, period_budget=195_000_000, ttl=950, use_time=20)
    usable = replace(tight, pay_on_usable=True)
    requests = [
        replace(offer, job="extra-1", request_budget=63_000_000),
        replace(offer, job="extra-2", request_budget=64_000_000),
    ]
    return {
        "single": simulate(policy, [first], days),
        "race": simulate(policy, [first, second], days),
        "outage": simulate(policy, [second], days),
        "no_reads": simulate(policy, [first], [replace(o, reads=0) for o in days]),
        "short_ttl": simulate(replace(policy, ttl=180), [first], days),
        "slow_proof": simulate(policy, [replace(first, proof_time=1200)], days),
        "high_gas_units": simulate(replace(policy, gas_units=20_000_000), [first], days),
        "price_spike": simulate(policy, [first], [replace(o, gas_price=51) for o in days]),
        "race_outage": simulate(usable, pair, outage),
        "standby": simulate(usable, pair, days, standby=standby),
        "standby_outage": simulate(replace(usable, ttl=1200), pair, outage, standby=standby),
        "standby_inclusion": simulate(tight, pair, outage, standby=standby),
        "standby_usable": simulate(usable, pair, outage, standby=standby),
        "requests": simulate(usable, pair, [*requests, *days], standby=standby),
    }


if __name__ == "__main__":
    print(json.dumps(scenarios(), sort_keys=True, indent=2))
