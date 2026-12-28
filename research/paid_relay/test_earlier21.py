"""Boundary and accounting checks on synthetic blocks and preauthenticated inputs."""
from dataclasses import replace
import unittest

from .bonded import Admission, BOND, PENALTY
from .bond_run import HIGH, TARGET
from .earlier21 import Reactive, Scheduled, ServiceLedger, compare, opening, report, service
from .emissions import UNIT, windows
from .native_market import DAY, PERIOD, Fact
from .settled import Offer


SOURCE = TARGET.source
READY = SOURCE + 7200
MIDNIGHT = service(TARGET) // DAY * DAY
BID = Offer("0x" + "11" * 20, 200 * UNIT, 180 * UNIT, SOURCE + PERIOD)
OTHER = Offer(HIGH, 240 * UNIT, 190 * UNIT, BID.expiry)
OUTPUT = b"x" * 32


def funded():
    ledger = ServiceLedger(TARGET.route, {HIGH: BOND, BID.worker: BOND}, start=MIDNIGHT - DAY)
    ledger.at(MIDNIGHT).settle_day(0)
    return ledger


def awarded(*, skipped=(), offers=(OTHER, BID)):
    sale = Scheduled(funded().at(READY), TARGET, READY, skipped=skipped)
    for offer in offers:
        sale.bid(offer)
    sale.ledger.at(sale.awarded_at)
    sale.select()
    return sale


class EarlierTests(unittest.TestCase):
    def test_cold_record_and_additional_duration(self):
        cold = report()["cold"]
        self.assertEqual(cold["readyUs"], 4_770_136_046)
        self.assertEqual(cold["roundedSeconds"], 4771)
        for key, start, fit in (("previous", 9600, False), ("earlier", 7200, True)):
            row = cold[key]
            self.assertEqual((row["open"], row["close"], row["award"], row["firstBindingSlot"]),
                             (start, start + 60, start + 300, start + 5100))
            self.assertEqual((row["bindBefore"], row["deliverBefore"]), (14100, 14400))
            self.assertEqual((row["serviceIndex"], row["allowance"]), (1, windows(funded().reserve)[1]))
            self.assertEqual(row["eligible"], fit)
        # Synthetic second observation. At 3900s a worker can bind on the last old slot.
        self.assertTrue(report(3_900_000_000)["returning"]["previous"]["eligible"])
        self.assertFalse(compare(3_900_000_001)["previous"]["eligible"])
        for invalid in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                compare(invalid)

    def test_reactive_opening(self):
        sale = Reactive(funded().at(READY), TARGET, READY)
        sale.bid(OTHER)
        sale.ledger.at(READY + 300)
        self.assertTrue(sale.bid(BID))
        sale.ledger.at(READY + 600)
        with self.assertRaisesRegex(ValueError, "bidding closed"):
            sale.bid(OTHER)
        self.assertEqual(sale.select(), BID.worker)
        self.assertEqual(sale.binding_time(4771), SOURCE + 12600)
        row = report()["cold"]["reactive"]
        self.assertEqual((row["award"], row["firstBindingSlot"]), (7800, 12600))
        self.assertTrue(row["eligible"])
        skipped = Reactive(funded().at(READY), TARGET, READY, skipped=(READY + 300,))
        skipped.ledger.at(READY + 300)
        with self.assertRaisesRegex(ValueError, "no bid block"):
            skipped.bid(BID)
        skipped.ledger.at(READY + 600)
        with self.assertRaisesRegex(ValueError, "selection still possible"):
            skipped.missed_selection()
        skipped.ledger.at(READY + 900)
        skipped.missed_selection()
        self.assertEqual(skipped.ledger.locked, 0)

    def test_six_budgets_and_midnight(self):
        ledger = funded()
        reserve = ledger.reserve
        for i, budget in enumerate(windows(reserve)):
            boundary = MIDNIGHT + i * PERIOD
            target = replace(TARGET, height=256 + 48 * i, source=boundary - 9600,
                             statement=bytes([i + 1]) * 32)
            available = boundary - 2400
            at = opening(target, available)
            self.assertEqual(at, max(available, MIDNIGHT))
            sale = Scheduled(ledger.at(at), target, available)
            self.assertEqual((sale.limit, ledger.locked), (budget, budget))
            self.assertEqual(ledger.next_period, boundary // PERIOD + 1)
            ledger.at(sale.awarded_at)
            sale.missed_selection()
            self.assertEqual((ledger.reserve, ledger.locked), (reserve, 0))
        # Existing free money alone doesn't authorize tomorrow's budget.
        target = replace(TARGET, source=MIDNIGHT + DAY - 9600, statement=b"n"*32)
        ledger.at(MIDNIGHT + DAY)
        with self.assertRaisesRegex(ValueError, "settled"):
            Scheduled(ledger, target, ledger.now - 2400)
        ledger.settle_day(1)
        self.assertEqual(Scheduled(ledger, target, ledger.now - 2400).limit, windows(ledger.earned)[0])

    def test_require_evidence_budget_and_slot(self):
        ledger = funded().at(READY)
        for at in (None, READY - 1, READY + 1):
            with self.assertRaises(ValueError):
                Scheduled(ledger, TARGET, at)
        for gap in (SOURCE, READY):
            with self.assertRaises(ValueError):
                Scheduled(ledger, TARGET, READY, skipped=(gap,))
        with self.assertRaisesRegex(ValueError, "off-grid"):
            Scheduled(ledger, replace(TARGET, source=SOURCE - 1), READY)
        empty = ServiceLedger(TARGET.route, {}, start=MIDNIGHT).at(READY)
        with self.assertRaisesRegex(ValueError, "unfunded"):
            Scheduled(empty, TARGET, READY)
        with self.assertRaisesRegex(ValueError, "opening block"):
            Scheduled(ledger.at(READY + 1), TARGET, READY)
        with self.assertRaisesRegex(ValueError, "too late"):
            Scheduled(ledger.at(SOURCE + 13500), TARGET, READY)
        self.assertEqual((ledger.locked, ledger.retired), (0, set()))

    def test_delays_never_extend_the_deadline(self):
        delay = compare(4_771_000_000, available_at=READY + 1, skipped=(READY + 300,))["earlier"]
        self.assertEqual((delay["open"], delay["award"], delay["firstBindingSlot"]), (7800, 8100, 12900))
        self.assertFalse(compare(4_771_000_000, available_at=SOURCE + 9000)["earlier"]["eligible"])
        sale = awarded(skipped=(SOURCE + 7500, SOURCE + 12600))
        self.assertEqual(sale.awarded_at, SOURCE + 7800)
        self.assertEqual(sale.binding_time(4771), SOURCE + 12900)
        for instant in (7800, 7801, 12600):
            sale.ledger.at(SOURCE + instant)
            with self.assertRaises(ValueError):
                sale.submit(BID.worker, OUTPUT)
        sale.ledger.at(SOURCE + 12900)
        sale.submit(BID.worker, OUTPUT)

    def test_auction_uses_only_one_budget(self):
        ledger = funded().at(READY)
        sale = Scheduled(ledger, TARGET, READY)
        fresh = replace(TARGET, statement=b"y" * 32)
        with self.assertRaises(ValueError):
            Scheduled(ledger, fresh, READY)
        self.assertEqual(ledger.locked, sale.limit)
        ledger.at(sale.awarded_at)
        sale.missed_selection()
        with self.assertRaisesRegex(ValueError, "already auctioned"):
            Scheduled(ledger, TARGET, READY)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            Scheduled(ledger.at(SOURCE + 9600), fresh, READY, earlier=False)
        ledger.last_height = fresh.height
        with self.assertRaisesRegex(ValueError, "stale height"):
            Scheduled(ledger, fresh, READY)
        self.assertEqual(ledger.reserve, ledger.earned)

    def test_no_reopening_at_skipped_selection(self):
        sale = Scheduled(funded().at(READY), TARGET, READY, skipped=(SOURCE + 7500,))
        sale.bid(replace(OTHER, expiry=SOURCE + 7800))
        with self.assertRaisesRegex(ValueError, "short offer"):
            sale.bid(replace(BID, expiry=SOURCE + 7500))
        for when in (sale.choice, SOURCE + 7500, SOURCE + 7800):
            sale.ledger.at(when)
            with self.assertRaisesRegex(ValueError, "bidding closed"):
                sale.bid(BID)
            with self.assertRaises(ValueError):
                sale.select()
            if when < sale.awarded_at:
                with self.assertRaisesRegex(ValueError, "no selection block"):
                    sale.missed_selection()
        sale.missed_selection()
        self.assertEqual(sale.ledger.balances[HIGH], BOND)
        self.assertEqual(sale.ledger.reserve, sale.ledger.earned)

    def test_stale_at_award_or_binding(self):
        sale = Scheduled(funded().at(READY), TARGET, READY)
        sale.bid(BID)
        sale.ledger.at(sale.awarded_at).last_height = TARGET.height
        with self.assertRaisesRegex(ValueError, "stale height"):
            sale.select()
        sale.missed_selection()
        self.assertEqual(sale.ledger.reserve, sale.ledger.earned)
        sale = awarded()
        sale.ledger.at(SOURCE + 12300).last_height = TARGET.height
        with self.assertRaisesRegex(ValueError, "stale height"):
            sale.submit(BID.worker, OUTPUT)
        self.assertIsNone(sale.ledger.ready)

    def test_winner_binds_only_before_cutoff(self):
        better = replace(OTHER, proving=150 * UNIT)
        sale = awarded(offers=(BID, better))
        self.assertEqual(sale.leader, better)
        self.assertEqual(sale.ledger.locked, better.total)
        self.assertTrue(sale.fits(6300, 300))
        self.assertFalse(sale.fits(6301, 300))
        sale.ledger.at(sale.bind_at)
        with self.assertRaises(ValueError):
            sale.submit(HIGH, OUTPUT)
        sale.expire()
        self.assertEqual(sale.ledger.balances[PENALTY], BOND)
        self.assertEqual(sale.ledger.reserve, sale.ledger.earned)

    def test_strict_delivery_and_missing_evidence(self):
        for offset in (12300, 12900, 14399, 14400):
            sale = awarded()
            ledger = sale.ledger
            ledger.at(SOURCE + 12300)
            sale.submit(BID.worker, OUTPUT)
            ledger.at(sale.deadline + 720)
            with self.assertRaisesRegex(ValueError, "unresolved"):
                sale.settle()
            self.assertEqual(ledger.locked, BID.total)
            # Already authenticated facts, independent of the worker clock.
            sale.observe(Admission(b"h" * 32, "account", None, 0))
            fact = Fact(TARGET.route, TARGET.statement, sale.deadline, OUTPUT, b"c" * 20,
                        SOURCE + offset)
            sale.observe(Admission(b"h" * 32, "storage", None, 0), fact)
            self.assertEqual(sale.settle(), BID.total if 12300 < offset < 14400 else 0)
            with self.assertRaises(ValueError):
                sale.settle()
