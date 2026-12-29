"""Replay the scheduled bid clock on occupied native slots, without generating a proof.

The caller supplies the locally authenticated target, time of availability and
ordered bids. Skips describe an offline history, never a prediction or grant.
The deadline and reserve index belong to the source, even on late arrival.
"""
import argparse
import json

from research.indexed.compile_lab import verified
from research.indexed.state_machine import SLOT
from .bond_run import HIGH, TARGET
from .bonded import Auction, BOND, BondedLedger
from .emissions import UNIT
from .native_market import DAY, PERIOD, require
from .settled import Offer
from .timing20 import EVIDENCE, SHA, summary


SUPPORT = 24 * SLOT  # h304 through h328 in this fixture
SERVICE = 9600       # retain the original UTC budget, not the opening block's index
DELIVERY = 300


def service(target):
    require(type(target.source) is int and 0 <= target.source < (1 << 64) - PERIOD
            and (target.source + SERVICE) % PERIOD == 0,
            "off-grid source")
    return target.source + SERVICE


def occupied(when, skipped):
    """First nonempty native slot at or after a whole-second timestamp."""
    slot = (when + SLOT - 1) // SLOT * SLOT
    while slot in skipped:
        slot += SLOT
    return slot


class ServiceLedger(BondedLedger):
    rolling = False

    def _service_period(self, target, scheduled):
        if not scheduled:
            return super()._service_period(target, scheduled)
        boundary = service(target)
        day = boundary // DAY
        require(self.now // DAY == day and self.start + self.next_day * DAY >= day * DAY,
                "service day not settled")
        return boundary // PERIOD


def opening(target, available_at, *, earlier=True, skipped=(), rolling=False):
    boundary = service(target)
    require(type(available_at) is int and available_at >= target.source + SUPPORT,
            "missing or premature evidence")
    start = boundary if not earlier else boundary // DAY * DAY
    if earlier and rolling:
        start = available_at
    return occupied(max(start, available_at), skipped)


class Scheduled(Auction):
    """choice closes bidding even if the slot recording the award is late."""

    def __init__(self, ledger, target, available_at, *, earlier=True, skipped=()):
        require(isinstance(ledger, ServiceLedger), "service ledger")
        self.skipped = frozenset(skipped)
        require(all(type(t) is int and t % SLOT == 0 for t in self.skipped), "invalid slot")
        require(target.source not in self.skipped and target.source + SUPPORT not in self.skipped,
                "missing source or support")
        earliest = opening(target, available_at, earlier=earlier, skipped=self.skipped,
                           rolling=ledger.rolling)
        self.opened = ledger.now
        require(self.opened >= earliest and occupied(self.opened, self.skipped) == self.opened,
                "no opening block")
        deadline = target.source + PERIOD
        first_award = occupied(self.opened + self.bid_seconds, ())
        require(first_award + SLOT < deadline - DELIVERY, "too late to open")
        super().__init__(ledger, target, deadline, self.opened + self.bid_seconds, True,
                         bind_before=deadline - DELIVERY)

    @property
    def awarded_at(self):
        return occupied(self.choice, self.skipped)

    def bid(self, offer):
        # Even with no future skips, a quote expiring at the next slot cannot win.
        require(type(offer.expiry) is int and offer.expiry > self.opened + SLOT, "short offer")
        return super().bid(offer)

    def select(self):
        require(self.leader is not None and self.leader.expiry > self.awarded_at,
                "no live offer")
        require(self.awarded_at + SLOT < self.bind_at, "too late to award")
        require(self.target.height > self.ledger.last_height, "stale height")
        return super().select()

    def missed_selection(self):
        now = self.ledger.now
        require(now >= self.awarded_at and occupied(now, self.skipped) == now, "no selection block")
        super().missed_selection()

    def binding_time(self, seconds):
        require(type(seconds) is int and seconds > 0, "duration")
        return occupied(self.awarded_at + seconds, self.skipped)

    def fits(self, proof_seconds, relay_seconds):
        require(type(relay_seconds) is int and relay_seconds > 0, "relay duration")
        when = self.binding_time(proof_seconds)
        return when < self.bind_at and when + relay_seconds < self.deadline

    def submit(self, worker, output):
        require(occupied(self.ledger.now, self.skipped) == self.ledger.now, "no binding block")
        require(self.target.height > self.ledger.last_height, "stale height")
        super().submit(worker, output)


class Reactive(Scheduled):
    """Leave the next slot open for participants who learn the target at opening."""
    bid_seconds = 2 * SLOT

    def bid(self, offer):
        require(self.ledger.now < self.choice, "bidding closed")
        require(occupied(self.ledger.now, self.skipped) == self.ledger.now, "no bid block")
        return super().bid(offer)


def compare(ready_us, *, available_at=TARGET.source + SUPPORT, skipped=()):
    """Apply one observed dispatch-to-packed-output interval to both schedules."""
    require(type(ready_us) is int and ready_us > 0, "duration")
    seconds = (ready_us + 999_999) // 1_000_000
    skipped = frozenset(skipped)
    source = TARGET.source
    deadline = source + PERIOD
    offers = (Offer(HIGH, 240 * UNIT, 190 * UNIT, deadline),
              Offer("0x" + "11" * 20, 200 * UNIT, 180 * UNIT, deadline))
    report = dict(readyUs=ready_us, roundedSeconds=seconds)
    for name in ("previous", "earlier", "reactive"):
        day = service(TARGET) // DAY * DAY
        ledger = ServiceLedger(TARGET.route, {o.worker: BOND for o in offers}, start=day - DAY)
        ledger.at(day).settle_day(0)
        earlier = name != "previous"
        ledger.at(opening(TARGET, available_at, earlier=earlier, skipped=skipped))
        auction = Reactive if name == "reactive" else Scheduled
        sale = auction(ledger, TARGET, available_at, earlier=earlier, skipped=skipped)
        for offer in offers:
            sale.bid(offer)
        ledger.at(sale.awarded_at)
        winner = sale.select()
        # Simulate only time spent by the winning worker. No unverified output or payout.
        binding = sale.dispatch(winner, lambda _: sale.binding_time(seconds))
        report[name] = dict(open=sale.opened - source, close=sale.choice - source,
                            award=sale.awarded_at - source, firstBindingSlot=binding - source,
                            bindBefore=sale.bind_at - source, deliverBefore=sale.deadline - source,
                            worker=winner, price=sale.leader.total, allowance=sale.limit,
                            serviceIndex=service(TARGET) // PERIOD % 6,
                            eligible=sale.fits(seconds, DELIVERY))
    return report


def report(returning_us=None):
    measured = summary(json.loads(verified(EVIDENCE, SHA)))
    result = dict(cold=compare(measured["update"]["readyElapsedUs"]))
    if returning_us is not None:
        result["returning"] = compare(returning_us)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--returning-us", type=int, help="Additional elapsed microseconds through packing")
    print(json.dumps(report(parser.parse_args().returning_us), indent=2))
