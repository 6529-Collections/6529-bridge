"""Offline NIC service with a finite sponsor and two possible senders.

Each run has one fixed feed and a contiguous schedule. Its one-based duty
number identifies the only payable job for that checkpoint, independent of
sender. All jobs assume valid existing evidence. No signing, verification of
new proofs, network access or actual settlement takes place.

Money is integer gwei. Timing inputs use seconds except sample delays in
microseconds. Each duty reserves funds at its source boundary through the
destination poll. The horizon starts cold and ends after the last spacing.
"""

import json
import math
from collections import Counter, deque
from dataclasses import dataclass, replace

from ethproof.sepolia_sample import verified
from .delivery_budget import BASE, BLOCK_PERIOD, local_runs
from .settlement_window import report

US = 1_000_000


@dataclass(frozen=True)
class Duty:
    number: int
    delay_us: int  # Included block timestamp to first common finality poll
    primary_s: int | None  # Processing and inclusion after source finality, None for offline
    standby_s: int | None  # Additional seconds from activation to inclusion


@dataclass(frozen=True)
class Terms:
    lifetime_s: int
    gas: int
    budget: int
    source_s: int = 480
    spacing_s: int = BLOCK_PERIOD
    reserve_s: int = 60
    activate_s: int = 90  # After source finality
    gas_price: int = 1
    reward: int = 100_000
    attempt_cost: int = 50_000
    # Set before the job. Zero reproduces offers without a settlement guard.
    settlement_allowance_s: int = 0


def _validate(terms, duties):
    if (not duties or any(type(v) is not int or v < 0 for v in vars(terms).values())
            or not terms.spacing_s or not terms.gas or not terms.gas_price):
        raise ValueError("invalid schedule or pricing")
    for number, duty in enumerate(duties, 1):
        if type(duty.number) is not int or duty.number != number:
            raise ValueError("expected exactly one record per consecutive duty")
        if type(duty.delay_us) is not int or duty.delay_us < 0 or any(
                v is not None and (type(v) is not int or v < 0)
                for v in (duty.primary_s, duty.standby_s)):
            raise ValueError("invalid delay")


def _delivery(terms, duty, net, attempts):
    # Senders that start work bear its cost. Only the first submits, so
    # only one pays gas. There is no foreknowledge of the finality poll.
    primary = duty.primary_s
    if primary is not None:
        net["primary"] -= terms.attempt_cost
        attempts["primary"] += 1
    if duty.standby_s is not None and (primary is None or primary > terms.activate_s):
        net["standby"] -= terms.attempt_cost
        attempts["standby"] += 1
        alternate = terms.activate_s + duty.standby_s
        if primary is None or alternate < primary:
            return "standby", alternate
    return "primary", primary


def _coverage(windows, horizon, reserve):
    # The latest finalized checkpoint replaces the previous one. A request
    # can either pin that snapshot at start or require it throughout use.
    pinned = current = 0
    for i, (start, deadline) in enumerate(windows):
        successor = windows[i + 1][0] if i + 1 < len(windows) else None
        stop = min(horizon, deadline)
        pinned += max(0, (min(stop, successor) if successor is not None else stop) - start)
        current += max(0, (min(stop, successor - reserve) if successor is not None else stop) - start)
    return dict(horizon_us=horizon, covered_us=pinned, coverage_pct=round(100 * pinned / horizon, 3),
                current_us=current, current_pct=round(100 * current / horizon, 3))


def simulate(terms, duties):
    duties = tuple(duties)
    _validate(terms, duties)
    gas_bill = terms.gas * terms.gas_price
    offer = gas_bill + terms.reward
    remaining = terms.budget
    net = {"primary": 0, "standby": 0}
    attempts = Counter()
    horizon = len(duties) * terms.spacing_s * US
    published = peak = 0
    pending = deque()
    windows = []
    last_inclusion = -1
    stalled = False
    records = []
    for duty in duties:
        source = (duty.number - 1) * terms.spacing_s * US
        while pending and pending[0][0] <= source:
            _, refund = pending.popleft()
            remaining += refund
        record = dict(duty=duty.number, credit=0)
        records.append(record)
        if stalled:
            record["status"] = "blocked"
            continue
        if remaining < offer:
            record["status"] = "unfunded"
            stalled = True
            continue
        operator, delivery = _delivery(terms, duty, net, attempts)
        # At the point of submission the operator budgets time through
        # expected inclusion. This decision never reads the observed poll.
        needed = terms.settlement_allowance_s + terms.reserve_s if terms.settlement_allowance_s else 0
        if delivery is None or terms.source_s + delivery + needed > terms.lifetime_s:
            record["status"] = "missing" if delivery is None else "withheld"
            stalled = True  # No valid successor without this publication.
            continue
        age = terms.source_s + delivery
        final_age = age * US + duty.delay_us
        observed = source + final_age
        if (source + age * US <= last_inclusion or (windows and observed <= windows[-1][0])):
            raise ValueError("requires ordered inclusions and distinct ordered polls")
        last_inclusion = source + age * US
        net[operator] -= gas_bill
        published += 1
        record.update(sender=operator, included_s=age, final_age_us=final_age)
        deadline = (terms.lifetime_s - terms.reserve_s) * US
        windows.append((observed, source + deadline))
        remaining -= offer
        pending.append((observed, offer if final_age > deadline else 0))
        peak = max(peak, len(pending))
        if final_age > deadline:
            record["status"] = "expired" if final_age > terms.lifetime_s * US else "insufficient_time"
            continue
        # Inclusive application boundary. A single instant earns the
        # agreed credit but adds zero duration to the interval union.
        record.update(status="usable", credit=offer)
        net[operator] += offer

    remaining += sum(refund for _, refund in pending)
    counts = Counter(record["status"] for record in records)
    usable = counts["usable"]
    spend = terms.budget - remaining
    losses = sum(max(0, -v) for v in net.values())
    roles = {}
    for role, balance in net.items():
        sent = sum(record.get("sender") == role for record in records)
        wins = sum(record.get("sender") == role and record["status"] == "usable" for record in records)
        cost = attempts[role] * terms.attempt_cost + (sent - wins) * gas_bill
        if wins * terms.reward - cost != balance:
            raise ValueError("operator accounting mismatch")
        roles[role] = dict(attempts=attempts[role], sent=sent, wins=wins, at_risk_cost=cost,
                           reward_to_break_even=(cost + wins - 1) // wins if wins else None)
    return dict(
        duties=records, counts=dict(counts), usable=usable, published=published,
        sponsor_spend=spend, remaining=remaining,
        sponsor_per_usable=(spend + usable - 1) // usable if usable else None,
        spend_plus_loss_per_usable=(spend + losses + usable - 1) // usable if usable else None,
        total_gas=published * terms.gas, unreimbursed_gas_cost=(published - usable) * gas_bill,
        operator_net=net, operator_loss=losses, roles=roles,
        peak_reserved=peak * offer, **_coverage(windows, horizon, terms.reserve_s * US),
    )


def scenarios():
    """Assign one correlated poll delay per synthetic duty in recorded order."""
    directory = BASE / "settlement"
    sample = verified()  # Authenticates block membership, never the observer's clock.
    summary = report(directory)
    rows = [json.loads(line) for line in (directory / "confirmed.jsonl").read_bytes().splitlines()]
    if (not summary["finished"] or summary["confirmed"] != 120
            or tuple(row["block"]["n"] for row in rows) != sample.included):
        raise ValueError("incomplete or reordered sample")
    gas = local_runs(json.loads((BASE / "delivery.json").read_bytes()))["nic-native"]
    base = Terms(lifetime_s=1800, gas=gas["average_gas"], budget=170_000_000)
    duties = [Duty(i, math.ceil(row["age"] * US), 60, None)
              for i, row in enumerate(rows, 1)]
    slow = [replace(d, primary_s=240) if d.number % 5 == 0 else d for d in duties]
    backup = [replace(d, standby_s=60) for d in slow]
    outage = [replace(d, primary_s=None) if d.number % 5 == 0 else d for d in backup]
    cases = {
        "pilot_control": (replace(base, source_s=0, lifetime_s=1200),
                          [replace(d, primary_s=summary["assumed_age_at_inclusion_s"]) for d in duties]),
        "short": (replace(base, lifetime_s=1200), duties),
        "normal": (base, duties),
        "source_23_slots": (replace(base, source_s=690), duties),
        "slow": (base, slow),
        "standby": (base, backup),
        "standby_outage": (base, outage),
        "four_epochs": (replace(base, spacing_s=BLOCK_PERIOD // 2), duties),
        "two_epochs": (replace(base, spacing_s=BLOCK_PERIOD // 4), duties),
        "overlap": (replace(base, lifetime_s=3600), duties),
        "missing": (replace(base, lifetime_s=3600), [replace(d, standby_s=None) for d in outage]),
        "capped": (replace(base, budget=50_000_000), duties),
        "amsterdam_floor": (replace(base, gas=gas["amsterdam_mean_floor"]), duties),
        "guarded_short": (replace(base, lifetime_s=1200, settlement_allowance_s=1200), duties),
        "guarded_standby": (replace(base, settlement_allowance_s=1200), backup),
        "guarded_forty": (replace(base, lifetime_s=2400, settlement_allowance_s=1200,
                                 spacing_s=BLOCK_PERIOD // 4), backup),
        "guarded_sixty_five": (replace(base, lifetime_s=3900, settlement_allowance_s=1200), backup),
    }
    return {name: simulate(terms, jobs) for name, (terms, jobs) in cases.items()}


if __name__ == "__main__":
    print(json.dumps({name: {k: v for k, v in run.items() if k != "duties"}
                      for name, run in scenarios().items()}, indent=2))
