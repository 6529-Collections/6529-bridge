"""Experimental block reservations and award-time issuance on the 300 s clock.

The native caller supplies ordered occupied blocks, authenticated targets and
the actual validator awards. Only the bonded auction may price a hold.
"""
from dataclasses import dataclass

from research.indexed.state_machine import SLOT
from .earlier21 import SUPPORT, ServiceLedger, service
from .emissions import BPS, PROPOSER_BPS, SUPPLY_CAP, UNIT, day_issuance
from .native_market import DAY, PERIOD, require

SERVICE_LIMIT = 10_000 * UNIT


@dataclass
class Envelope:
    gross: int
    reserved: int = 0
    minted: int = 0
    last: int = -1


class RollingLedger(ServiceLedger):
    """One currency and calendar. Existing issuance and award rules stay separate."""

    rolling = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        require(type(self.bps) is int and 0 <= self.bps <= BPS, "bridge share")
        self.days = {}
        self.hold = None

    def _day(self):
        return (self.now - self.start) // DAY

    def begin(self, day):
        # Reserve headroom for outstanding validator awards, even during a backlog.
        require(day == self._day() == self.next_day + len(self.days), "day order")
        prior = sum(d.gross - d.minted for d in self.days.values())
        self.days[day] = Envelope(min(day_issuance(day), SUPPLY_CAP - self.issued - prior))

    def record_block(self):
        """Last operation of an occupied block. A gap earns no credit."""
        day = self._day()
        require(day in self.days and self.now % SLOT == 0, "block clock")
        d = self.days[day]
        i, count = self.now % DAY // SLOT, DAY // SLOT
        require(i > d.last, "duplicate block")
        maximum = d.gross * self.bps // BPS
        delta = (i + 1) * maximum // count - i * maximum // count
        d.reserved += min(delta, self.limit - self.reserve - self.locked - d.reserved)
        d.last = i
        self.audit()

    def _service_period(self, target, scheduled):
        if not scheduled:
            return super()._service_period(target, scheduled)
        ready = target.source + SUPPORT
        day = self._day()
        require(day in self.days and ready // DAY == self.now // DAY
                and ready <= self.now < target.source + PERIOD, "service time")
        require(self.days[day].last < self.now % DAY // SLOT, "block already closed")
        return service(target) // PERIOD

    def _hold(self, slot):
        day = self._day()
        # Freeze only already-issued cash and prior block reservations.
        limit = min(SERVICE_LIMIT, self.reserve + self.days[day].reserved)
        require(limit > 0 and self.hold is None, "unfunded or duplicate")
        cash = min(self.reserve, limit)
        self.reserve -= cash
        self.locked += cash
        self.hold = (day, cash, limit)
        return limit

    def price_hold(self, limit, price):
        day, cash, frozen = self.hold
        require(0 <= price <= limit == frozen, "price")
        if price:
            require(day == self._day() and day in self.days, "award day closed")
            d = self.days[day]
            issue = max(0, price - cash)
            require(issue <= d.reserved, "unreserved")
            d.reserved -= issue
            d.minted += issue
            self.earned += issue
            self.issued += issue
        self.locked += price - cash
        self.reserve += max(0, cash - price)
        self.hold = None

    def settle_day(self, day, *, proposer_paid=None, voter_paid=None):
        require(day in self.days and day == self.next_day < self._day(), "unsettled day")
        require(not self.hold or self.hold[0] != day, "close bidding first")
        d = self.days[day]
        net = d.gross - d.minted
        proposer = net * PROPOSER_BPS // BPS
        voter = net - proposer
        p = proposer if proposer_paid is None else proposer_paid
        v = voter if voter_paid is None else voter_paid
        require(type(p) is int and type(v) is int and 0 <= p <= proposer and 0 <= v <= voter,
                "validator payment")
        self.issued += p + v
        del self.days[day]
        self.next_day += 1
        self.audit()
        return dict(total=d.gross, bridge=d.minted, proposer=proposer, voter=voter)

    def audit(self):
        super().audit()
        require(self.issued + sum(d.gross - d.minted for d in self.days.values())
                <= SUPPLY_CAP, "unpaid supply")
        if self._day() in self.days:
            d = self.days[self._day()]
            require(0 <= d.reserved <= d.gross * self.bps // BPS - d.minted
                    and self.reserve + self.locked + d.reserved <= self.limit, "reservation")
