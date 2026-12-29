"""Economic and clock controls independent of the Ethereum test runner."""
from dataclasses import replace
import unittest

from .bonded import Auction, Admission, BOND, BondedLedger, PENALTY, FEES
from .bond_messages import quote_digest
from .bond_run import HIGH, SOURCE, TARGET, USERS, start
from .emissions import UNIT
from .native_market import DAY, Fact
from .settled import Offer

WIN = "0x" + "11"*20
OTHER = "0x" + "12"*20
HEAD = b"h"*32
OUT = b"x"*32
RELAY = b"r"*20
FEE = 4844736 * 10**11
SLOT = 3814912 * 10**11


def opened():
    at = SOURCE + 9600
    ledger = BondedLedger(TARGET.route, {WIN: BOND+UNIT, HIGH: BOND, OTHER: 1},
                          start=at//DAY*DAY-DAY)
    ledger.at(at).settle_day(0)
    return Auction(ledger, TARGET, SOURCE+14400, at+60, True,
                   quote_digest=lambda q: quote_digest(HEAD, q))


def committed(name="scheduled"):
    a = start(name, WIN)
    a.ledger.at(a.bind_at)
    a.submit(WIN, OUT)
    return a


def proof(a, payer=HIGH):
    a.ledger.at(a.deadline+720)
    a.observe(Admission(HEAD, "account", payer, FEE))


def absence(a, payer=HIGH):
    a.observe(Admission(HEAD, "storage", payer, SLOT), Fact(TARGET.route, TARGET.statement, a.deadline))


class BondTests(unittest.TestCase):
    def test_compact_floor_and_proof_lengths(self):
        from .floor_cost import report, compression
        r = report(compact=True)
        self.assertEqual(r["prepare"]["size"]+r["confirm"]["size"], 133512)
        self.assertEqual(r["total"], 5327100)
        self.assertEqual(r["minimumNonzeroBytesToRemove"], 8178)
        parts = compression()
        self.assertEqual(parts["proof"]["original"], 96048)
        self.assertEqual(parts["fixed"]["original"]+parts["dynamic"]["original"], 25536)
        self.assertEqual(sum(x["gasBefore"] for x in parts.values()), 4844610)

    def test_only_winner_can_start_once(self):
        a = opened()
        calls = []
        a.bid(Offer(HIGH, 4, 4, a.deadline))
        self.assertRaises(ValueError, a.dispatch, HIGH, calls.append)
        a.bid(Offer(WIN, 3, 3, a.deadline))
        self.assertEqual(a.ledger.balances[HIGH], BOND)
        a.ledger.at(a.choice)
        self.assertEqual(a.select(), WIN)
        self.assertRaises(ValueError, a.dispatch, HIGH, calls.append)
        a.dispatch(WIN, calls.append)
        self.assertRaises(ValueError, a.dispatch, WIN, calls.append)
        self.assertEqual(calls, [TARGET])
        self.assertIsNone(a.ledger.ready)
        a.ledger.at(a.bind_at)
        self.assertRaises(ValueError, a.submit, HIGH, OUT)
        self.assertRaises(ValueError, a.submit, WIN, bytes(32))
        a.submit(WIN, OUT)
        self.assertRaises(ValueError, a.submit, WIN, OUT)

    def test_rank_and_funded_replacement(self):
        a = opened()
        offers = [Offer(WIN, 1, 3, a.deadline), Offer(WIN, 2, 2, a.deadline),
                  Offer(HIGH, 1, 3, a.deadline)]
        for order in (offers, reversed(offers)):
            a = opened()
            for offer in order:
                a.bid(offer)
            self.assertRaises(ValueError, a.bid, Offer(OTHER, 1, 1, a.deadline))
            self.assertRaises(ValueError, a.bid, Offer(WIN, 1, 1, a.choice))
            self.assertRaises(ValueError, a.bid, Offer(WIN, a.limit, 1, a.deadline))
            self.assertEqual(a.leader, min(offers[:2], key=a.quote_digest))
            self.assertEqual(a.ledger.balances[a.escrow], BOND)
            self.assertEqual(a.ledger.balances[HIGH], BOND)
            self.assertEqual(a.ledger.balances[OTHER], 1)
            a.ledger.audit()

    def test_missed_selection_releases_funding(self):
        for offer in (True, False):
            a = opened()
            if offer:
                a.bid(Offer(HIGH, 2, 2, a.deadline))
            a.ledger.at(a.choice+1)
            self.assertRaises(ValueError, a.select)
            a.missed_selection()
            self.assertEqual(a.ledger.balances[HIGH], BOND)
            self.assertEqual(a.ledger.locked, 0)
            self.assertNotIn(PENALTY, a.ledger.balances)
            self.assertRaises(ValueError, a.missed_selection)

    def test_missed_selection_refunds_only_the_selected_pool(self):
        for with_bid in (False, True):
            ledger = BondedLedger(TARGET.route, {WIN: BOND, OTHER: 1, **USERS})
            ledger.at(SOURCE + 7200)
            for owner, deposit in USERS.items():
                ledger.request(owner, 0, TARGET.height, SOURCE + 9600, deposit)
            ledger.request(OTHER, 0, TARGET.height + 1, SOURCE + 9600, 1)
            sale = Auction(ledger, TARGET, SOURCE + 9599, ledger.now + 60, False)
            if with_bid:
                sale.bid(Offer(WIN, 2, 2, sale.deadline))
            ledger.at(sale.choice + 1)
            sale.missed_selection()
            self.assertRaises(ValueError, sale.missed_selection)
            self.assertEqual({k: ledger.balances[k] for k in USERS}, USERS)
            self.assertEqual((ledger.balances[WIN], ledger.balances[OTHER]), (BOND, 0))
            self.assertEqual(list(ledger.requests), [(OTHER, 0)])
            self.assertIsNone(ledger.job)
            ledger.audit()

    def test_no_bound_output_returns_every_deposit(self):
        for window in (True, False):
            a = start("accelerated", WIN, windowed=window)
            a.ledger.at(a.bind_at - int(window))
            self.assertRaises(ValueError, a.expire)
            a.ledger.at(a.ledger.now+1)
            self.assertRaises(ValueError, a.submit, WIN, OUT)
            a.expire()
            self.assertEqual(a.ledger.balances[PENALTY], BOND)
            for index, (payer, value) in enumerate(USERS.items()):
                self.assertEqual(a.ledger.balances[payer], value + (22*UNIT if not index else 0))
            self.assertRaises(ValueError, a.ledger.open, TARGET, a.deadline, a.ledger.now+1, scheduled=False)

    def test_worker_clock_and_early_window(self):
        self.assertFalse(start("accelerated", WIN, windowed=True).fits(2532, 300))
        self.assertTrue(start("scheduled", WIN, windowed=True).fits(2532, 300))
        a = start("accelerated", WIN, early=True)
        self.assertTrue(a.fits(2532, 300))
        self.assertFalse(a.fits(5400, 300))
        self.assertRaises(ValueError, a.submit, WIN, OUT)
        a.ledger.at(a.choice+5160)
        a.submit(WIN, OUT)
        self.assertRaises(ValueError, a.expire)

    def test_same_header_first_payer_only(self):
        a = committed()
        proof(a)
        saved = a.ledger.balances.copy()
        self.assertRaises(ValueError, a.observe, Admission(HEAD, "account", HIGH, FEE))
        self.assertRaises(ValueError, a.observe, Admission(OUT, "storage", HIGH, SLOT),
                          Fact(TARGET.route, TARGET.statement, a.deadline))
        for when in (a.deadline-1, a.deadline+1):
            self.assertRaises(ValueError, a.observe, Admission(HEAD, "storage", HIGH, SLOT),
                              Fact(TARGET.route, TARGET.statement, when))
        self.assertRaises(ValueError, a.observe, Admission(HEAD, "receipt", HIGH, SLOT),
                          Fact(TARGET.route, TARGET.statement, a.deadline))
        self.assertEqual(a.ledger.balances, saved)
        absence(a)
        self.assertEqual(a.settle(), 0)
        self.assertEqual(a.ledger.balances[HIGH]-22*UNIT, 3840352*10**11)
        self.assertRaises(ValueError, a.settle)

    def test_two_payers_and_late_at_cutoff(self):
        a = committed()
        proof(a)
        second = next(iter(USERS))
        late = Fact(TARGET.route, TARGET.statement, a.deadline, OUT, RELAY, a.deadline)
        a.observe(Admission(HEAD, "receipt", second, 4718336*10**11), late)
        self.assertFalse(a.settle())
        self.assertEqual(a.ledger.balances[HIGH]-22*UNIT, 1655264*10**11)
        self.assertEqual(a.ledger.balances[second]-22*UNIT, 1281664*10**11)
        self.assertEqual(a.ledger.balances[PENALTY], 175*UNIT//100)
        self.assertEqual(a.ledger.balances[WIN], 26*UNIT-BOND)

    def test_self_cleanup_loses_money(self):
        a = opened()
        a.bid(Offer(WIN, 1, 1, a.deadline))
        a.ledger.at(a.choice)
        a.select()
        a.ledger.at(a.bind_at)
        a.submit(WIN, OUT)
        proof(a, WIN)
        absence(a, WIN)
        a.settle()
        self.assertEqual(BOND+UNIT-a.ledger.balances[WIN], 175*UNIT//100+FEE+SLOT)
        self.assertEqual(a.ledger.balances[FEES], FEE+SLOT)

    def test_success_returns_bond_and_actual_courier_gets_paid(self):
        a = committed("accelerated")
        proof(a)
        fact = Fact(TARGET.route, TARGET.statement, a.deadline, OUT, RELAY, a.deadline-1)
        a.observe(Admission(HEAD, "storage", HIGH, 4093440*10**11), fact)
        self.assertEqual(a.settle(), 380*UNIT)
        self.assertEqual(a.ledger.balances[WIN], 226*UNIT)
        self.assertEqual(a.ledger.balances["evm:"+RELAY.hex()], 180*UNIT)
        self.assertNotIn(PENALTY, a.ledger.balances)
        self.assertLess(a.ledger.balances[HIGH], 22*UNIT)

    def test_cached_facts_without_payer_still_refund(self):
        a = committed("accelerated")
        a.ledger.at(a.deadline+720)
        self.assertRaises(ValueError, a.observe, Admission(HEAD, "account", None, FEE))
        a.observe(Admission(HEAD, "account", None, 0))
        a.observe(Admission(HEAD, "storage", None, 0), Fact(TARGET.route, TARGET.statement, a.deadline))
        self.assertFalse(a.settle())
        self.assertEqual(a.ledger.balances[PENALTY], BOND)
        self.assertFalse(a.ledger.reimbursed)
        for index, (owner, deposit) in enumerate(USERS.items()):
            self.assertEqual(a.ledger.balances[owner], deposit + (22*UNIT if not index else 0))

    def test_shared_account_reward_paid_once(self):
        a = committed()
        ledger = a.ledger.at(a.deadline)
        a.park()
        ledger.at(ledger.now + 9600)
        later = replace(TARGET, statement=OUT, height=312, source=ledger.now)
        b = Auction(ledger, later, ledger.now+14400, ledger.now+60, True)
        b.bid(Offer(HIGH, 2, 2, b.deadline))
        ledger.at(b.choice)
        b.select()
        ledger.at(b.bind_at)
        b.submit(HIGH, HEAD)
        ledger.at(b.deadline+720)
        payer = next(iter(USERS))
        # The account arrives for A. B uses it and settles first.
        a.observe(Admission(HEAD, "account", payer, FEE))
        b.observe(Admission(HEAD, "account", None, 0))
        for market in (b, a):
            market.observe(Admission(HEAD, "storage", WIN, SLOT),
                           Fact(TARGET.route, market.target.statement, b.deadline))
            self.assertFalse(market.settle())
        self.assertEqual(ledger.balances[payer], 22*UNIT + 1655264*10**11)
        self.assertEqual(ledger.balances[WIN], 23*UNIT + 2*2185088*10**11)
        self.assertEqual(ledger.balances[PENALTY], 415*UNIT//100)
        self.assertEqual(len(ledger.reimbursed), 3)
        self.assertEqual(ledger.locked, 0)
        ledger.audit()

    def test_park_preserves_debt_during_next_window(self):
        a = committed()
        ledger = a.ledger.at(a.deadline)
        self.assertRaises(ValueError, a.expire)
        self.assertRaises(ValueError, a.settle)
        a.park()
        self.assertEqual(ledger.locked, 380*UNIT)
        ledger.at(ledger.now + 9600)
        later = replace(TARGET, statement=OUT, height=312, source=ledger.now)
        b = Auction(ledger, later, ledger.now+14400, ledger.now+60, True)
        b.bid(Offer(HIGH, 2, 2, b.deadline))
        ledger.at(b.choice)
        b.select()
        ledger.at(b.bind_at)
        b.submit(HIGH, HEAD)
        a.observe(Admission(HEAD, "account", next(iter(USERS)), FEE))
        absence(a, next(iter(USERS)))
        a.settle()
        self.assertEqual(ledger.locked, 4)
        self.assertEqual(ledger.balances[b.escrow], BOND)
        self.assertEqual(ledger.job[0], later)
        ledger.audit()
