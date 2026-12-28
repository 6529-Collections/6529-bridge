"""Native ledger proposal. Inputs are authenticated facts in a single currency era.

The caller models consensus ordering, wallet authentication, finality and route
configuration. Neither the prover nor the relay can supply trusted facts.
"""
from dataclasses import dataclass

from .emissions import SUPPLY_CAP, UNIT, split, windows

PERIOD = 4 * 3600
DAY = 6 * PERIOD
MAX_REQUESTS = 64
LIMIT = (1 << 128) - 1


def require(ok, message):
    if not ok:
        raise ValueError(message)


def amount(n):
    return type(n) is int and 0 < n <= LIMIT


@dataclass(frozen=True)
class Target:
    route: bytes  # pinned network, currency era, destination chain, gate and wrapper
    parent: bytes
    statement: bytes  # derived from domain, parent and complete typed native claim
    height: int
    source: int  # seconds in this whole-second lab profile


@dataclass(frozen=True)
class Fact:
    route: bytes
    statement: bytes
    observed: int  # authenticated Ethereum block time
    output: bytes = b""  # empty only for proved absence at this block
    courier: bytes = b""
    delivered: int = 0


@dataclass(frozen=True)
class Request:
    owner: str
    minimum: int
    until: int
    deposit: int


class Ledger:
    """Sequential, bounded auction for one pinned destination and currency."""

    def __init__(self, route, accounts, *, start=0, bps=10, limit=60_000 * UNIT, first_day=0, issued=0):
        require(len(route) == 32 and all(amount(v) for v in accounts.values()), "genesis")
        require(0 <= issued <= SUPPLY_CAP and 0 <= limit <= LIMIT and start >= 0 and start % DAY == 0,
                "issuance configuration")
        self.issued, self.start = issued, start
        self.route = route
        self.bps, self.limit = bps, limit
        self.next_day = first_day
        self.planned_day = -1
        self.now = self.next_period = self.reserve = self.locked = self.earned = 0
        self.balances = dict(accounts)
        self.initial = sum(accounts.values())
        self.last_height = 0
        self.requests = {}
        self.ids = set()
        self.paid = set()
        self.job = None
        self.pending = {}

    def at(self, now):
        require(type(now) is int and self.now <= now < 1 << 64, "clock")
        self.now = now
        return self

    def audit(self):
        escrow = sum(r.deposit for r in self.requests.values())
        escrow += sum(r.deposit for _, requests, _ in self.pending.values() for r in requests.values())
        require(0 <= self.reserve + self.locked <= self.limit and min(self.reserve, self.locked) >= 0,
                "reserve cap")
        require(all(0 <= v <= LIMIT for v in self.balances.values()), "account bounds")
        require(self.initial + self.earned == sum(self.balances.values()) + escrow + self.reserve + self.locked,
                "conservation")

    def settle_day(self, day, *, proposer_paid=None, voter_paid=None):
        # Called by settlement only. Omitted inputs model full participation.
        require(day == self.next_day and self.now >= self.start + (day + 1) * DAY, "unsettled day")
        row = split(day, self.issued, self.bps, self.reserve + self.locked, self.limit)
        p = row["proposer"] if proposer_paid is None else proposer_paid
        v = row["voter"] if voter_paid is None else voter_paid
        require(type(p) is int and type(v) is int and 0 <= p <= row["proposer"] and 0 <= v <= row["voter"],
                "validator payment")
        self.issued += row["bridge"] + p + v
        self.earned += row["bridge"]
        self.reserve += row["bridge"]
        self.next_day += 1
        self.audit()
        return row

    def submit(self, owner, nonce, body):
        """Lab payload inside an authenticated native envelope. No assigned opcode."""
        require(type(body) is bytes and len(body) == 32, "request size")
        minimum = int.from_bytes(body[:8], "big")
        until_ms = int.from_bytes(body[8:16], "big")
        deposit = int.from_bytes(body[16:], "big")
        require(until_ms % 1000 == 0, "trial requires whole seconds")
        self.request(owner, nonce, minimum, until_ms // 1000, deposit)

    def request(self, owner, nonce, minimum, until, deposit):
        """A native authenticated CHECKPOINT_REQUEST. No synthetic top-up path."""
        key = owner, nonce
        require(len(self.requests) < MAX_REQUESTS, "batch closed")
        require(key not in self.ids and type(nonce) is int and 0 <= nonce < 1 << 64, "request id")
        require(amount(deposit) and self.balances.get(owner, 0) >= deposit, "balance")
        require(type(minimum) is int and minimum > self.last_height, "already covered")
        require(type(minimum) is int and 0 < minimum < 1 << 64
                and type(until) is int and self.now < until <= (self.now // PERIOD + 1) * PERIOD, "request")
        self.balances[owner] -= deposit
        self.ids.add(key)
        self.requests[key] = Request(owner, minimum, until, deposit)
        self.audit()

    def cancel(self, key):
        require(key in self.requests and (self.job is None or key not in self.job[3]), "in flight")
        request = self.requests[key]
        require(self.now >= request.until, "still open")
        self.balances[request.owner] += self.requests.pop(key).deposit
        self.audit()

    def _service_period(self, target, scheduled):
        return self.now // PERIOD

    def _hold(self, slot):
        require(self.reserve, "unfunded or duplicate")
        if self.planned_day != self.now // DAY:
            self.envelopes = windows(self.reserve)
            self.planned_day = self.now // DAY
        budget = self.envelopes[slot % 6]
        require(0 < budget <= self.reserve, "no budget")
        self.locked += budget
        self.reserve -= budget
        return budget

    def open(self, target, until, bid_end, *, scheduled):
        """Only native state selects the exact eligible target, not a bidder."""
        require(type(scheduled) is bool and self.job is None and target.route == self.route and target.statement not in self.paid, "route")
        require(target.height > self.last_height and target.statement not in self.pending, "stale height")
        require(len(target.statement) == len(target.parent) == 32 and target.statement != bytes(32)
                and target.parent != bytes(32) and 0 < target.height < 1 << 64, "target")
        slot = self._service_period(target, scheduled)
        end = (slot + 1) * PERIOD
        require(self.now < bid_end < until <= end and target.source <= self.now
                and until <= target.source + PERIOD, "freshness")
        if scheduled:
            require(slot >= self.next_period, "unfunded or duplicate")
            budget = self._hold(slot)
            self.next_period = slot + 1
            selected = []
        else:
            # An accelerated job must finish before the next regular window.
            selected = sorted(k for k, r in self.requests.items()
                              if r.minimum <= target.height and until <= r.until)
            budget = sum(self.requests[k].deposit for k in selected)
            require(0 < budget <= LIMIT and until < end, "no matching requests")
        self.job = target, until, bid_end, selected, budget
        self.best = self.ready = None
        self.audit()
        return budget

    def bid(self, worker, proving, delivery):
        """Public, native pay-as-bid auction. Keep the first offer at the lowest total."""
        require(self.job is not None and self.now < self.job[2], "bidding closed")
        require(isinstance(worker, str) and worker and amount(proving) and amount(delivery) and proving + delivery <= self.job[4], "ask")
        if self.best is None or proving + delivery < sum(self.best[1:]):
            self.best = worker, proving, delivery

    def commit(self, worker, output):
        require(self.job is not None and self.job[2] <= self.now < self.job[1], "timing")
        require(self.best and self.best[0] == worker and self.ready is None
                and len(output) == 32 and output != bytes(32), "supplier")
        self.ready = output, self.now

    def park(self):
        """Keep committed liabilities while waiting for destination finality."""
        require(self.job and self.ready and self.now >= self.job[1], "not pending")
        statement = self.job[0].statement
        deposits = {k: self.requests.pop(k) for k in self.job[3]}
        self.pending[statement] = self.job, deposits, (self.best, self.ready)
        self.job = None
        self.audit()

    def reconcile(self, fact):
        """Settle one parked statement without changing the active auction."""
        require(fact.statement in self.pending, "unknown statement")
        job, requests, pair = self.pending.pop(fact.statement)
        active = self.job, self.requests, self.best, self.ready
        self.job, self.requests = job, requests
        self.best, self.ready = pair
        try:
            paid = self._settle(fact)
        except ValueError:
            self.pending[fact.statement] = job, requests, pair
            raise
        finally:
            self.job, self.requests, self.best, self.ready = active
        if paid:
            # A later auction may already hold its own deposits. Do not unwind those.
            locked = self.job[3] if self.job else ()
            for k, r in list(self.requests.items()):
                if k not in locked and r.minimum <= self.last_height:
                    self.balances[r.owner] += self.requests.pop(k).deposit
        self.audit()
        return paid

    def resolve(self, fact=None):
        paid = self._settle(fact)
        self.audit()
        return paid

    def _settle(self, fact=None):
        """Require an already finalized destination fact for any committed work."""
        require(self.job is not None, "closed")
        target, until, bid_end, selected, budget = self.job
        require(self.now >= bid_end, "bidding open")
        success = False
        if self.ready is None:
            require(self.best is None or self.now >= until, "worker pending")
        else:
            output, committed = self.ready
            require(fact is not None and fact.route == self.route and fact.statement == target.statement
                    and fact.observed <= self.now, "unproven")
            if fact.output:
                require(len(fact.output) == 32 and len(fact.courier) == 20
                        and fact.courier != bytes(20) and 0 < fact.delivered <= fact.observed,
                        "bad fact")
                success = fact.output == output and committed < fact.delivered < until
            else:
                require(not fact.courier and fact.delivered == 0, "bad absence")
            require(success or fact.observed >= until, "need cutoff proof")

        cost = 0
        changes = {}
        if success:
            worker, proving, delivery = self.best
            changes[worker] = proving
            # Model credit_unbound to the exact courier address, even before enrollment.
            relay = "evm:" + fact.courier.hex()
            changes[relay] = changes.get(relay, 0) + delivery
            cost = proving + delivery
        refunds = set(selected)
        if success:
            # A scheduled checkpoint satisfies overlapping requests for free.
            refunds.update(k for k, r in self.requests.items() if r.minimum <= target.height)
        # Proportional allocation by cumulative differences, exact even for base units.
        cumulative = 0
        for k in sorted(refunds):
            r = self.requests[k]
            charge = 0
            if k in selected:
                old = cumulative
                cumulative += r.deposit
                charge = cost * cumulative // budget - cost * old // budget
            changes[r.owner] = changes.get(r.owner, 0) + r.deposit - charge
        require(all(self.balances.get(k, 0) + v <= LIMIT for k, v in changes.items()), "credit bounds")
        for k, change in changes.items():
            self.balances[k] = self.balances.get(k, 0) + change
        for k in refunds:
            del self.requests[k]
        if success:
            self.last_height = max(self.last_height, target.height)
            self.paid.add(target.statement)
        if not selected:
            self.reserve += budget - cost
            self.locked -= budget
        self.job = None
        return cost
