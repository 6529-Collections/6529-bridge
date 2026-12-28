"""Private, offline D226 sensitivity model. No wallet or contract calls.

Read a local native_delivery JSON report. This prices replay, never authenticates
the chain. Seconds and integer wei throughout, except the input base fee in gwei.
The hourly payroll and extra daily jobs are hypothetical. They do not change the
native consensus rule, pay block proposers or issue tokens.
"""

import argparse
from collections import Counter, deque
from dataclasses import dataclass
import json
from pathlib import Path

DAY, HOUR, SLOT = 86400, 3600, 300
GWEI = 10**9
BUDGET = 250_000_000 * GWEI
COMPRESSED = 850_000  # Hypothesis: one verification covers the complete missing prefix.
TDH = 690_000  # Separate daily publication assumption, not a second TDH vote.
ATTEMPT = 400_000 * GWEI  # Illustrative proof preparation, excluding gas.


@dataclass(frozen=True)
class Batch:
    slot: int
    height: int
    epoch: int
    cumulative_gas: int


def measurements(data):
    """Account for every roster call exactly once with the following relay."""
    rows = data["receipts"]
    if [r["action"] for r in rows[:2]] != ["feed", "reader"]:
        raise ValueError("missing deployments")
    if (any(type(r["gas"]) is not int or r["gas"] <= 0 for r in rows)
            or len({r["tx"] for r in rows}) != len(rows)):
        raise ValueError("invalid or repeated receipt")
    deployment = rows[0]["gas"] + rows[1]["gas"]
    height = epoch = slot = relay = roster = 0
    batches = []
    days = set()
    for row in rows[2:]:
        if row["action"] == "roster":
            if row["day"] in days:
                raise ValueError("duplicate roster")
            days.add(row["day"])
            roster += row["gas"]
            continue
        if (row["action"] != "relay" or row["first"] != height + 1
                or any(type(row[k]) is not int for k in ("first", "slot", "height", "epoch"))
                or not 1 <= row["height"] - height <= min(16, row["slot"] - slot)
                or not epoch <= row["epoch"] <= row["slot"] // 8):
            raise ValueError("noncontiguous native prefix")
        slot, height, epoch = row["slot"], row["height"], row["epoch"]
        relay += row["gas"]
        batches.append(Batch(slot, height, epoch, relay + roster))
    if (not batches or rows[-1]["action"] != "relay" or height != data["heights"]
            or slot != height + data["skipped"] or epoch != data["final"][0]
            or relay != data["relayGas"] or deployment + relay + roster != data["gas"]):
        raise ValueError("receipt totals or terminal prefix disagree")
    elapsed = slot * SLOT
    return batches, dict(receipts=len(rows), deployments=deployment, roster_gas=roster,
                         relay_gas=relay, elapsed_s=elapsed, blocks=height, slots=slot,
                         batches=len(batches), rosters=len(days),
                         gas_per_day=((relay + roster) * DAY + elapsed - 1) // elapsed)


def bounty(kind, allowance, base_gwei, elapsed):
    """Section 2.4 proposals. TDH uses linear interpolation through 06:00 UTC."""
    if (any(type(v) is not int for v in (allowance, base_gwei, elapsed))
            or min(allowance, base_gwei) <= 0 or elapsed < 0):
        raise ValueError("invalid quote")
    if kind == "tdh":
        premium = min(30_000_000 * GWEI, 15_000_000 * GWEI * elapsed // 19800)
    else:
        seconds, cap = {"checkpoint": (600, 5_000_000), "execution": (300, 2_000_000)}[kind]
        premium = GWEI * min(cap, 100_000 << min(6, elapsed // seconds))
    return allowance * base_gwei * GWEI * 11 // 10 + premium


class Payroll:
    """First accepted job closes even if its proof-bound account is ineligible."""

    def __init__(self, identities, budget=BUDGET):
        if type(budget) is not int or budget < 0:
            raise ValueError("invalid budget")
        self.identities = frozenset(identities)
        self.closed = {}
        self.credits = Counter()
        self.optional = deque()
        self.spent = self.peak = 0
        self.budget = budget

    def room(self, opened, price):
        while self.optional and self.optional[0][0] <= opened - DAY:
            self.spent -= self.optional.popleft()[1]
        return self.spent + price <= self.budget

    def accept(self, job, *, at, payee, submitter, price, optional=False):
        # A verified result is assumed. The sender cannot redirect the payee.
        if job in self.closed:
            return 0
        if type(price) is not int or price < 0:
            raise ValueError("invalid offer")
        if optional and not self.room(at, price):
            raise ValueError("unfunded hourly job")
        self.closed[job] = (at, submitter, payee)
        if payee not in self.identities:
            return 0
        self.credits[payee] += price
        if optional:
            self.optional.append((at, price))
            self.spent += price
            self.peak = max(self.peak, self.spent)
        return price


def simulate(batches, base_gwei, *, compressed=False, missed=(), standby=False,
             volunteer=False, lifetime=7200, finality=1000, reserve=60):
    """One independent counterfactual. All accepted batches retain native rules.

    Treat slot zero as UTC midnight. Source finalization is approximated by
    the epoch boundary plus two epochs. The earlier finalized states inside
    a catch-up do not claim additional duties. Optional slots require room at
    opening for the eventual quote. This assumes the quote can be anticipated.
    """
    if (not batches or batches[-1].slot * SLOT < DAY or
            any(type(v) is not int or v < 0 for v in (lifetime, finality, reserve))):
        raise ValueError("invalid service inputs")
    missed = set(missed)
    payroll = Payroll({"A", "B", "daily"})
    net = Counter(A=0, B=0)
    totals = Counter()
    events = []
    hours, floor_days = set(), set()
    last = Batch(0, 0, 0, 0)
    complete = batches[-1].slot * SLOT // DAY
    # Compare complete UTC days only. The trailing partial day remains
    # visible in evidence totals and never gets counted as a complete day.
    for day in range(complete):
        opened = day * DAY + 1800
        at = day * DAY + 6 * HOUR
        price = bounty("tdh", TDH, base_gwei, at - opened)
        totals["tdh"] += payroll.accept(("tdh", day), at=at, payee="daily",
                                         submitter="daily", price=price)
    for batch in batches:
        ready = batch.slot * SLOT
        if ready >= complete * DAY:
            break
        day = ready // DAY
        finalized_at = (batch.epoch + 2) * 8 * SLOT
        # A batch arriving after an hour boundary may still prove a
        # checkpoint finalized during the preceding hour. It can never
        # claim a duty opened at or after that checkpoint's finalization.
        hour = (finalized_at - 1) // HOUR
        if not batch.epoch or batch.epoch <= last.epoch or hour in hours:
            continue
        floor = day not in floor_days
        opened = day * DAY if floor else hour * HOUR
        if not opened < finalized_at <= ready:
            continue
        delayed = hour in missed
        # A single attempted delivery takes 60s after the signed batch.
        # The alternate starts after a 120s timeout. Both costs are sunk.
        at = ready + (180 if delayed else 60)
        operator = "B" if delayed else "A"
        gas = COMPRESSED if compressed else batch.cumulative_gas - last.cumulative_gas
        price = bounty("checkpoint", gas, base_gwei, at - opened)
        paid_slot = floor or payroll.room(opened, price)
        if not paid_slot and not volunteer:
            continue
        if delayed and not standby:
            hours.add(hour)
            net["A"] -= ATTEMPT
            continue
        job = ("checkpoint", hour)
        # Only this post receives a credit. Off-slot submissions still advance
        # the accepted prefix, reducing the work for the next delivery.
        credit = payroll.accept(job, at=at, payee=operator, submitter=operator,
                                price=price, optional=not floor) if paid_slot else 0
        cost = gas * base_gwei * GWEI
        net[operator] += credit - cost - ATTEMPT
        if delayed:
            net["A"] -= ATTEMPT
        age = at - batch.epoch * 8 * SLOT + finality + reserve
        totals["usable"] += int(age <= lifetime)
        totals["gas"] += gas
        totals["floor" if floor else "optional"] += credit
        hours.add(hour)
        if floor:
            floor_days.add(day)
        events.append(dict(hour=hour, floor=floor, start=last.height + 1, end=batch.height,
                           paid=credit, operator=operator, gas=gas, app_age=age))
        last = batch
    through = next((b for b in reversed(batches) if b.slot * SLOT < complete * DAY), last)
    total = sum(payroll.credits.values())
    # The amount still owed in work is separate from payroll spend. This
    # estimate adds the 10% allowance for remaining gas, with no new premium.
    backlog = through.cumulative_gas - last.cumulative_gas
    allowance = (COMPRESSED if compressed and backlog else backlog) * base_gwei * GWEI * 11 // 10
    return dict(days=complete, posts=len(events), paid=sum(e["paid"] > 0 for e in events),
                checkpoint_floors=len(floor_days), tdh_posts=complete, usable=totals["usable"],
                quoted_gas=totals["gas"], floor_wei=totals["floor"], tdh_wei=totals["tdh"],
                optional_wei=totals["optional"], rolling_peak_wei=payroll.peak,
                total_wei=total, daily_wei=(total + complete - 1) // complete,
                daily_with_backlog_wei=(total + allowance + complete - 1) // complete,
                operator_net_wei=dict(net), delivered=last.height,
                backlog_blocks=through.height - last.height,
                backlog_raw_gas=backlog, trailing_raw_gas=batches[-1].cumulative_gas - through.cumulative_gas,
                trailing_blocks=batches[-1].height - through.height, events=events)


def study(data):
    batches, measured = measurements(data)
    cases = {}
    for profile, compressed in (("raw", False), ("compressed", True)):
        for price in (1, 10, 50, 200, 1000):
            cases[f"{profile}_{price}"] = simulate(batches, price, compressed=compressed)
    missed = range(0, batches[-1].slot * SLOT // HOUR, 5)
    cases["primary_misses"] = simulate(batches, 1, missed=missed)
    cases["alternate"] = simulate(batches, 1, missed=missed, standby=True)
    cases["volunteer"] = simulate(batches, 50, volunteer=True)
    return dict(measurements=measured, cases={name: {k: v for k, v in result.items() if k != "events"}
                                              for name, result in cases.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    print(json.dumps(study(json.loads(parser.parse_args().report.read_bytes())), indent=2))
