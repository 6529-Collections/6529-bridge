from dataclasses import replace
import unittest

from .emissions import R0, SUPPLY_CAP, UNIT
from .native_market import DAY, PERIOD, MAX_REQUESTS, Ledger, Target, Fact

ROUTE, PARENT, CLAIM, OUTPUT = (bytes([i]) * 32 for i in range(1, 5))
COURIER = bytes(20 - 1) + b"\x01"
RELAY = "evm:" + COURIER.hex()
TARGET = Target(ROUTE, PARENT, CLAIM, 304, DAY)
FACT = Fact(ROUTE, CLAIM, DAY + 90, OUTPUT, COURIER, DAY + 80)


def ledger(**kw):
    return Ledger(ROUTE, {"a": 300, "b": 200, "c": 500}, **kw).at(DAY)


def ready(l, scheduled=False):
    if scheduled:
        l.settle_day(0)
    else:
        for i, u in enumerate("abc"):
            l.request(u, i, 304-i, DAY+100, l.balances[u])
    l.open(TARGET, DAY+100, DAY+25, scheduled=scheduled)
    l.bid("slow", 500, 100)
    l.bid("winner", 300, 80)
    l.bid("tie", 350, 30)
    l.at(DAY+25).commit("winner", OUTPUT)
    return l.at(DAY+100)


class NetworkTests(unittest.TestCase):
    def test_request_payload(self):
        l = ledger()
        body = (304).to_bytes(8, "big") + ((DAY+500)*1000).to_bytes(8, "big") + (50).to_bytes(16, "big")
        for bad in (body[:-1], body+b"x", body[:15]+b"\x01"+body[16:], bytes(32)):
            with self.assertRaises(ValueError):
                l.submit("a", 30, bad)
            self.assertEqual(l.balances["a"], 300)
        l.submit("a", 30, body)
        self.assertEqual(l.balances["a"], 250)
        self.assertEqual(l.requests["a", 30].until, DAY+500)
        with self.assertRaises(ValueError):
            l.submit("a", 30, body)

    def test_actual_issuance_and_early_settle(self):
        l = ledger()
        with self.assertRaises(ValueError):
            l.settle_day(0, voter_paid=R0)
        share = l.settle_day(0, voter_paid=0, proposer_paid=3)
        self.assertEqual(l.issued, R0 // 1000 + 3)
        self.assertEqual(share["bridge"], R0 // 1000)
        for day in (0, 1):
            with self.assertRaises(ValueError):
                l.settle_day(day)
        l = ledger(issued=SUPPLY_CAP - 1999)
        self.assertEqual(l.settle_day(0)["bridge"], 1)
        self.assertEqual(l.at(DAY*2).settle_day(1)["bridge"], 0)

    def test_six_windows_pay_once(self):
        l = ledger()
        initial = l.settle_day(0)["bridge"]
        for i in range(6):
            t = DAY + i * PERIOD
            target = replace(TARGET, height=304+i, source=t, statement=bytes([30+i])*32)
            l.at(t).open(target, t + PERIOD, t + 60, scheduled=True)
            l.bid("operator", 120 * UNIT, 200 * UNIT)
            l.at(t+60).commit("operator", OUTPUT)
            fact = replace(FACT, statement=target.statement, delivered=t+4500, observed=t+5000)
            self.assertEqual(l.at(t+5000).resolve(fact), 320*UNIT)
            with self.assertRaises(ValueError):
                l.resolve(fact)
            with self.assertRaises(ValueError):
                l.open(replace(target, height=1000, statement=b"z"*32), t+PERIOD, t+5100, scheduled=True)
        self.assertEqual(l.reserve, initial - 6 * 320 * UNIT)
        self.assertEqual(l.issued, R0)
        self.assertEqual(l.balances[RELAY], 1200 * UNIT)

    def test_urgent_pool_without_emissions(self):
        l = ready(ledger())
        self.assertEqual(l.resolve(FACT), 380)
        self.assertEqual(l.balances, {"a": 186, "b": 124, "c": 310, "winner": 300, RELAY: 80})
        self.assertEqual(l.reserve + l.earned, 0)
        with self.assertRaises(ValueError):
            l.request("a", 0, 305, DAY+110, 20)
        with self.assertRaises(ValueError):
            l.request("b", 10, 304, DAY+110, 5)
        with self.assertRaises(ValueError):
            l.open(TARGET, DAY+110, DAY+101, scheduled=False)

    def test_schedule_covers_unselected_users(self):
        l = ledger()
        l.request("a", 1, 304, DAY+100, 300)
        l.request("b", 2, 305, DAY+200, 200)
        ready(l, scheduled=True)
        self.assertEqual(l.resolve(FACT), 380)
        self.assertEqual(l.balances["a"], 300)
        self.assertEqual(l.balances["b"], 0)
        with self.assertRaises(ValueError):
            l.cancel(("b", 2))
        l.at(DAY+200).cancel(("b", 2))
        self.assertEqual(l.balances["b"], 200)

    def test_parked_publication_releases_only_free_requests(self):
        l = ledger()
        l.request("a", 1, 303, DAY+200, 100)
        l.request("a", 2, 304, DAY+400, 200)
        ready(l, scheduled=True)
        l.park()
        l.open(replace(TARGET, height=312, statement=PARENT, parent=CLAIM), DAY+300, DAY+150, scheduled=False)
        self.assertEqual(l.reconcile(FACT), 380)
        self.assertEqual(l.balances["a"], 100)
        self.assertEqual(list(l.requests), [("a", 2)])
        self.assertEqual(l.at(DAY+150).resolve(), 0)
        self.assertEqual(l.balances["a"], 300)

    def test_unregistered_replacement_courier(self):
        l = ready(ledger())
        replacement = bytes.fromhex("23" * 20)
        with self.assertRaises(ValueError):
            l.resolve(replace(FACT, courier=bytes(20)))
        self.assertEqual(l.resolve(replace(FACT, courier=replacement)), 380)
        self.assertEqual(l.balances["evm:" + replacement.hex()], 80)
        self.assertNotIn(RELAY, l.balances)
        self.assertEqual(l.balances["winner"], 300)
        with self.assertRaises(ValueError):
            l.resolve(FACT)

    def test_unavailable_early_and_wrong_facts(self):
        l = ready(ledger())
        absent = Fact(ROUTE, CLAIM, DAY+99)
        for invalid in (None, absent, replace(FACT, route=PARENT), replace(FACT, statement=PARENT),
                        replace(FACT, observed=DAY+101), replace(FACT, observed=DAY+79),
                        replace(FACT, output=PARENT), replace(FACT, courier=b"")):
            with self.assertRaises(ValueError):
                l.resolve(invalid)
            l.audit()
        self.assertEqual(l.at(DAY+600).resolve(FACT), 380)

    def test_exclusive_deadline_and_no_precommit_credit(self):
        for invalid in (Fact(ROUTE, CLAIM, DAY+100), replace(FACT, observed=DAY+100, delivered=DAY+100),
                        replace(FACT, observed=DAY+100, delivered=DAY+25),
                        replace(FACT, observed=DAY+100, output=PARENT)):
            l = ready(ledger())
            self.assertEqual(l.resolve(invalid), 0)
            self.assertEqual(l.balances, {"a": 300, "b": 200, "c": 500})

    def test_slow_finality_does_not_spend_next_reserve(self):
        l = ready(ledger(limit=600 * UNIT), scheduled=True)
        held = l.locked
        l.park()
        with self.assertRaises(ValueError):
            l.open(TARGET, DAY+120, DAY+110, scheduled=False)
        self.assertEqual(l.at(2*DAY).settle_day(1)["bridge"], 0)
        next_target = replace(TARGET, height=312, source=2*DAY, statement=PARENT, parent=CLAIM)
        l.open(next_target, 2*DAY+100, 2*DAY+30, scheduled=True)
        l.bid("next", 1, 1)
        with self.assertRaises(ValueError):
            l.reconcile(replace(FACT, route=PARENT))
        l.audit()
        self.assertGreater(l.locked, held)
        self.assertEqual(l.reconcile(FACT), 380)
        self.assertEqual(l.best[0], "next")
        self.assertEqual(l.at(2*DAY+100).resolve(), 0)
        self.assertEqual(l.reserve, 600 * UNIT - 380)

    def test_pending_urgent_and_new_round(self):
        l = ready(ledger())
        l.park()
        self.assertFalse(l.requests)
        l.settle_day(0)
        l.open(replace(TARGET, height=312, statement=PARENT, parent=CLAIM), DAY+300, DAY+150, scheduled=True)
        self.assertEqual(l.reconcile(FACT), 380)
        self.assertEqual(l.at(DAY+150).resolve(), 0)
        self.assertEqual(l.reserve, l.earned)
        with self.assertRaises(ValueError):
            l.reconcile(FACT)

    def test_bounded_batches_and_no_offer(self):
        l = ledger()
        for i in range(MAX_REQUESTS):
            l.request("a", i, 301, DAY+100, 1)
        with self.assertRaises(ValueError):
            l.request("a", MAX_REQUESTS, 301, DAY+100, 1)
        l.open(TARGET, DAY+100, DAY+30, scheduled=False)
        with self.assertRaises(ValueError):
            l.bid("expensive", MAX_REQUESTS, 1)
        with self.assertRaises(ValueError):
            l.at(DAY+30).bid("late", 1, 1)
        self.assertEqual(l.resolve(), 0)
        self.assertEqual(l.balances["a"], 300)

    def test_smallest_units_no_cross_subsidy(self):
        for price in range(2, 11):
            l = ledger()
            for owner, deposit in zip("abc", (2, 3, 5)):
                l.request(owner, 1, 300, DAY+100, deposit)
            l.open(TARGET, DAY+100, DAY+30, scheduled=False)
            l.bid(RELAY, price-1, 1)
            l.at(DAY+30).commit(RELAY, OUTPUT)
            with self.assertRaises(ValueError):
                l.at(DAY+100).cancel(("a", 1))
            self.assertEqual(l.resolve(FACT), price)
            self.assertEqual(l.balances[RELAY], price)
            self.assertEqual(sum(l.balances[u] for u in "abc"), 1000-price)
