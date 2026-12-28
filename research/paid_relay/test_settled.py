import unittest
from dataclasses import replace
from itertools import permutations

from .floor_cost import report
from .settled import Offer, choose


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.a = Offer("0x" + "11" * 20, 200, 180, 20)
        self.b = Offer("0x" + "22" * 20, 190, 190, 20)

    def test_total_then_address_independent_of_input_order(self):
        for pair in permutations([self.a, self.b]):
            self.assertEqual(choose(pair, 380, 19), self.a)
        cheap = replace(self.b, delivery=189)
        self.assertEqual(choose([self.a, cheap], 380, 19), cheap)

    def test_one_authenticated_offer_per_worker(self):
        for other in (self.a, replace(self.a, delivery=100)):
            with self.assertRaisesRegex(ValueError, "duplicate worker"):
                choose([self.a, other], 500, 10)
        for key in ("0x", "0x" + "00"*20, "0x" + "11"*21):
            with self.assertRaisesRegex(ValueError, "worker address"):
                choose([replace(self.a, worker=key)], 500, 10)

    def test_gas_floor_includes_preparation_and_confirmation(self):
        cost = report()
        self.assertEqual(cost["minimumNonzeroBytesToRemove"], 9004)
        self.assertEqual(cost["prepare"]["total"], 1_490_350)
        self.assertEqual(cost["confirm"]["total"], 3_869_790)
        for key in ("prepare", "confirm"):
            tx = cost[key]
            self.assertEqual(tx["total"], sum(tx["fields"].values()) + tx["overhead"] + tx["base"])

    def test_exclusive_expiry_and_exact_budget(self):
        expired = replace(self.b, proving=1, expiry=19)
        self.assertEqual(choose([expired, self.a], 380, 19), self.a)
        for offers, budget, now in (([self.a], 379, 10), ([self.a], 380, 20),
                                    ([replace(self.b, delivery=0)], 400, 10), ([], 500, 10)):
            with self.assertRaisesRegex(ValueError, "no eligible bid"):
                choose(offers, budget, now)
