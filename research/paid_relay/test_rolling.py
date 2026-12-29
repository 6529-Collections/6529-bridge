"""Controlled timing on signed-input durations. No proof generation or payment authority."""
from copy import deepcopy
from dataclasses import replace
import unittest

from research.indexed.state_machine import SLOT
from .bond_run import TARGET
from .bonded import Admission, BOND
from .earlier21 import DELIVERY, SERVICE, SUPPORT, Reactive, Scheduled, ServiceLedger, opening
from .emissions import SUPPLY_CAP, UNIT, day_issuance
from .lifetime import measured, price
from .native_market import DAY, PERIOD, Fact
from .rolling import RollingLedger
from .settled import Offer


START = (TARGET.source + SERVICE) // DAY * DAY
WORKER = "0x" + "11" * 20


def target(i):
    return replace(TARGET, height=256 + 48 * i, source=START + i * PERIOD - SERVICE,
                   statement=bytes([i + 1]) * 32)


def offer(t, total=380 * UNIT):
    return Offer(WORKER, total // 2, total - total // 2, t.source + PERIOD)


def blocks(ledger, until, *, skip=()):
    first = ledger.days[ledger._day()].last + 1
    base = ledger.now // DAY * DAY
    start = max(base + first * SLOT, (ledger.now + SLOT - 1) // SLOT * SLOT)
    for at in range(start, min(base + DAY, until), SLOT):
        if at not in skip:
            ledger.at(at).record_block()
    ledger.at(until)


def rolling(**kw):
    ledger = RollingLedger(TARGET.route, {WORKER: BOND * 10}, start=START, **kw)
    ledger.at(START).begin(0)
    return ledger


def open_sale(ledger, i, cls=Reactive):
    t = target(i)
    ready = t.source + SUPPORT
    if ledger.rolling:
        blocks(ledger, ready)
    else:
        ledger.at(opening(t, ready))
    return cls(ledger, t, ready)


def award(a, amount=380 * UNIT):
    a.bid(offer(a.target, amount))
    if a.ledger.rolling:
        blocks(a.ledger, a.awarded_at)
    else:
        a.ledger.at(a.awarded_at)
    a.select()


class RollingTests(unittest.TestCase):
    def test_two_day_worker_balances(self):
        from .bonded import Auction, PENALTY, FEES
        from .sensitivity import ABSENCE, ACCOUNT, STORAGE, RECEIPT
        from .lifetime import profiles

        # Use the same two-slot bidding period for the pooled request.
        class Pooled(Auction):
            bid_seconds = 2 * SLOT

        relay, cleaner, helper = ("0x" + x * 20 for x in ("22", "33", "44"))
        users = {"u1": 300 * UNIT, "u2": 200 * UNIT, "u3": 500 * UNIT}
        seed = {WORKER: BOND, relay: 10 * UNIT, cleaner: UNIT, helper: UNIT, **users}
        ledger = RollingLedger(TARGET.route, seed, start=START)
        ledger.at(START).begin(0)
        account, result = ACCOUNT, ABSENCE
        out = b"x" * 32

        def select(sale):
            sale.bid(Offer(WORKER, 200 * UNIT, 180 * UNIT, sale.deadline))
            blocks(ledger, sale.awarded_at)
            sale.select()
            if sale.awarded_at < START + DAY <= sale.awarded_at + 4800:
                blocks(ledger, START + DAY)
                ledger.begin(1)
                self.assertEqual(ledger.settle_day(0)["bridge"], 1140 * UNIT)
                self.assertEqual(ledger.locked, 380 * UNIT)
            blocks(ledger, sale.awarded_at + 4800)
            sale.submit(WORKER, out)

        def deliver(sale, route, cost):
            select(sale)
            at = ledger.now + SLOT
            blocks(ledger, at + 3 * SLOT)
            head = sale.target.statement
            sale.observe(Admission(head, "account", relay, account))
            sale.observe(Admission(head, route, relay, cost - account),
                         Fact(TARGET.route, head, at, out, bytes.fromhex(relay[2:]), at))
            self.assertEqual(sale.settle(), 380 * UNIT)
            self.assertRaises(ValueError, sale.settle)

        deliver(open_sale(ledger, 1), "storage", STORAGE)
        deliver(open_sale(ledger, 2), "receipt", RECEIPT)
        blocks(ledger, START + 3 * PERIOD)
        request = replace(target(3), source=ledger.now - SUPPORT)
        for owner, deposit in users.items():
            ledger.request(owner, 0, request.height, ledger.now + 6900, deposit)
        deliver(Pooled(ledger, request, ledger.now + 6900, ledger.now + 600, False,
                       bind_before=ledger.now + 6300), "storage", STORAGE)
        self.assertEqual([ledger.balances[k] for k in users], [n * UNIT for n in (186, 124, 310)])

        miss = open_sale(ledger, 6)
        select(miss)
        blocks(ledger, miss.deadline + 3 * SLOT)
        miss.park()
        miss = deepcopy(miss)
        ledger = miss.ledger
        head = miss.target.statement
        miss.observe(Admission(head, "account", cleaner, account))
        miss.observe(Admission(head, "storage", helper, result),
                     Fact(TARGET.route, head, miss.deadline))
        self.assertEqual(miss.settle(), 0)
        self.assertEqual((ledger.reserve, ledger.locked), (380 * UNIT, 0))
        deliver(open_sale(ledger, 7), "storage", STORAGE)
        self.assertEqual((ledger.days[1].minted, ledger.reserve, ledger.locked), (0, 0, 0))
        balances = ledger.balances
        self.assertEqual(balances[WORKER] - seed[WORKER], 797 * UNIT)
        credit = balances["evm:" + relay[2:]]
        self.assertEqual(credit + balances[relay] - seed[relay], 7164377600 * 10**11)
        self.assertEqual(balances[cleaner] - UNIT, 1655264 * 10**11)
        self.assertEqual(balances[helper] - UNIT, 2185088 * 10**11)
        self.assertEqual(balances[PENALTY], 175 * UNIT // 100)
        self.assertEqual(balances[FEES], 3 * STORAGE + RECEIPT + account + result)
        ledger.audit()

        # Four deliveries and a mined duplicate. Unmined bids have no Ethereum charge.
        data, _ = measured()
        gas = profiles(data)[16][1]
        duplicate = data[16]["runs"]["returning"]["duplicateGas"]
        fee_wei = 10**9
        self.assertEqual(4 * gas * fee_wei, 19825160000000000)
        self.assertEqual(duplicate * fee_wei, 4956290000000000)

    def test_opening_requires_room_for_bidding_and_binding(self):
        for cls, last in ((Reactive, 12900), (Scheduled, 13200)):
            for i in range(1, 6):
                t = target(i)
                l = rolling()
                blocks(l, t.source + last)
                sale = cls(l, t, l.now)
                award(sale)
                self.assertLess(l.now + SLOT, sale.bind_at)
                l = rolling()
                blocks(l, t.source + last + SLOT)
                before = deepcopy(vars(l))
                with self.assertRaisesRegex(ValueError, "too late to open"):
                    cls(l, t, l.now)
                self.assertEqual(vars(l), before)

    def test_unpriced_hold_and_price_transition(self):
        l = rolling()
        sale = open_sale(l, 1)
        before = deepcopy(vars(l))
        self.assertRaises(ValueError, l.bid, WORKER, 1, 1)
        self.assertEqual(vars(l), before)
        sale.bid(offer(sale.target))
        blocks(l, sale.awarded_at)
        before = deepcopy(vars(l))
        for action, args in ((l.commit, (WORKER, b"x"*32)), (l.resolve, ()),
                             (l.price_hold, (sale.limit, 1))):
            self.assertRaises(ValueError, action, *args)
            self.assertEqual(vars(l), before)
        broken = deepcopy(l)
        broken.job = None
        self.assertRaises(ValueError, broken.audit)
        l.price_hold(sale.limit, sale.leader.total)
        self.assertIsNone(l.hold)
        self.assertEqual(l.job[4], l.locked)
        self.assertEqual(l.locked, sale.leader.total)
        self.assertRaises(ValueError, l.price_hold, sale.limit, sale.leader.total)
        l.at(sale.deadline).resolve()
        self.assertEqual((l.locked, l.reserve), (0, sale.leader.total))
        l.audit()

    def test_every_window_and_bid_clock(self):
        _, times = measured()
        self.assertEqual(times, dict(cold=4770136046, returning=4616276240))
        for cls, wait in ((Scheduled, 300), (Reactive, 600)):
            for i in range(6):
                old = ServiceLedger(TARGET.route, {WORKER: BOND}, start=START - DAY)
                old.at(START).settle_day(0)
                for ledger, index in ((old, i), (rolling(), i or 6)):
                    a = open_sale(ledger, index, cls)
                    award(a)
                    late = i == 0 and not ledger.rolling
                    start = 9600 if late else 7200
                    self.assertEqual(a.opened - a.target.source, start)
                    self.assertEqual(a.awarded_at - a.opened, wait)
                    bound = 13800 - start - wait
                    self.assertTrue(a.fits(bound, DELIVERY))
                    self.assertFalse(a.fits(bound + 1, DELIVERY))
                    for us in times.values():
                        self.assertEqual(a.fits((us + 999999) // 1000000, DELIVERY), not late)

    def test_startup_gaps_and_no_bid(self):
        l = rolling()
        t = target(0)
        with self.assertRaises(ValueError):
            Scheduled(l, t, t.source + SUPPORT)
        blocks(l, START + 12000, skip=(START,))
        d = l.days[0]
        cap = day_issuance(0) // 1000
        self.assertEqual(d.reserved, cap * 40 // 288 - cap // 288)
        a = Reactive(l, target(1), l.now)
        l.record_block()
        with self.assertRaisesRegex(ValueError, "duplicate"):
            l.record_block()
        self.assertLess(a.limit, d.reserved)
        l.at(a.awarded_at + SLOT)
        a.missed_selection()
        self.assertEqual((l.earned, l.issued, l.locked), (0, 0, 0))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            Reactive(l, replace(target(1), statement=b"x" * 32), a.opened)

    def test_midnight_restart_pending_and_refund(self):
        l = rolling(bps=40)
        a = open_sale(l, 6)
        a.bid(offer(a.target))
        a = deepcopy(a)
        l = a.ledger.at(a.awarded_at)
        a.select()
        self.assertEqual((l.earned, l.issued, l.locked), (380 * UNIT,) * 3)
        l.at(START + DAY).begin(1)
        self.assertEqual(l.settle_day(0)["bridge"], 380 * UNIT)
        self.assertEqual(l.issued, day_issuance(0))
        l.at(a.binding_time(4771))
        a.submit(WORKER, b"x" * 32)
        l.at(a.deadline + 720)
        a.park()
        a.observe(Admission(b"h" * 32, "account", None, 0))
        a.observe(Admission(b"h" * 32, "storage", None, 0),
                  Fact(TARGET.route, a.target.statement, a.deadline))
        self.assertEqual(a.settle(), 0)
        with self.assertRaises(ValueError):
            a.settle()
        self.assertEqual(l.reserve, 380 * UNIT)
        # Reuse the refund first, mint only the shortfall.
        next_sale = open_sale(l, 7)
        award(next_sale, 400 * UNIT)
        self.assertEqual((l.reserve, l.locked, l.days[1].minted), (0, 400 * UNIT, 20 * UNIT))
        l.audit()

    def test_supply_backlog_and_late_award(self):
        l = rolling(issued=SUPPLY_CAP - 10000 * UNIT)
        a = open_sale(l, 6)
        award(a, 5 * UNIT)
        l.at(START + DAY).begin(1)
        self.assertEqual(l.days[1].gross, 0)
        row = l.settle_day(0)
        self.assertEqual(row["proposer"] + row["voter"], 9995 * UNIT)
        self.assertEqual(l.issued, SUPPLY_CAP)
        l = rolling()
        t = target(6)
        blocks(l, START + DAY - 600)
        a = Reactive(l, t, t.source + SUPPORT)
        a.bid(offer(t))
        l.at(a.awarded_at).begin(1)
        with self.assertRaisesRegex(ValueError, "award day closed"):
            a.select()
        with self.assertRaisesRegex(ValueError, "close bidding"):
            l.settle_day(0)
        l.at(a.awarded_at + SLOT)
        a.missed_selection()
        self.assertEqual(l.settle_day(0)["bridge"], 0)
        self.assertEqual(l.balances[WORKER], BOND * 10)

    def test_cap_and_earnings(self):
        l = rolling(limit=400 * UNIT, bps=100)
        a = open_sale(l, 1)
        self.assertEqual(a.limit, 400 * UNIT)
        with self.assertRaisesRegex(ValueError, "terms"):
            a.bid(offer(a.target, a.limit + 1))
        award(a)
        blocks(l, a.bind_at)
        self.assertEqual((l.locked, l.days[0].reserved), (380 * UNIT, 20 * UNIT))
        a.expire()
        self.assertEqual(l.reserve, 380 * UNIT)
        b = open_sale(l, 2)
        award(b)
        self.assertEqual((l.issued, l.reserve, l.locked), (380 * UNIT, 0, 380 * UNIT))
        b.ledger.at(b.bind_at)
        b.expire()
        l.at(START + DAY).settle_day(0, proposer_paid=0, voter_paid=0)
        self.assertEqual(l.issued, 380 * UNIT)

    def test_last_feasible_award_after_skips(self):
        t = target(6)
        ready = t.source + SUPPORT
        for offset in (9000, 9300):
            l = rolling()
            blocks(l, ready)
            skipped = range(ready + 600, t.source + offset, SLOT)
            a = Reactive(l, t, ready, skipped=skipped)
            a.bid(offer(t))
            l.at(a.awarded_at)
            a.select()
            self.assertEqual(a.awarded_at - t.source, offset)
            self.assertEqual(a.fits(4771, DELIVERY), offset == 9000)

    def test_six_awards_and_payment(self):
        due = price(4956290, 4617, 20)
        l = rolling(bps=35)
        for i in range(1, 7):
            a = open_sale(l, i)
            award(a, due)
            blocks(l, a.binding_time(4617))
            if i == 6:
                l.begin(1)
            a.submit(WORKER, b"x" * 32)
            delivered = l.now + DELIVERY
            blocks(l, delivered + 720)
            header = bytes([i]) * 32
            a.observe(Admission(header, "account", None, 0))
            a.observe(Admission(header, "receipt", None, 0),
                      Fact(TARGET.route, a.target.statement, delivered, b"x" * 32, b"c" * 20, delivered))
            self.assertEqual(a.settle(), due)
        self.assertEqual(l.issued, 6 * due)
        self.assertEqual(l.settle_day(0)["bridge"], 6 * due)
        self.assertEqual(l.issued, day_issuance(0))
