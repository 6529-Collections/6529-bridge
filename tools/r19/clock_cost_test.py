"""Receipt checks for the local clock build. Requires the same Anvil artifacts as clock_operator."""

from unittest import TestCase

from . import clock_cost as cost


class ClockCostTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.measurements = cost.measure()
        cls.cases = cls.measurements["cases"]

    def test_setup_and_direct_delivery(self):
        direct = self.measurements["direct_setup"]
        self.assertEqual(sum(r["gas"] for r in direct.values()), 11_184_614)
        plain = self.cases["direct"]
        self.assertEqual(plain["final_height"], 48)
        self.assertEqual((plain["first"]["gas"], plain["first"]["bytes"]), (7_012_022, 33_668))
        self.assertTrue(plain["quote_open"])
        self.assertFalse(self.cases["direct_late"]["quote_open"])
        self.assertEqual(self.cases["direct_late"]["final_height"], 48)

    def test_competing_operators(self):
        race = self.cases["direct_race"]
        self.assertEqual(race["final_height"], 48)
        first, second = race["first"], race["competitor"]
        self.assertEqual(first["calldata_hash"], second["calldata_hash"])
        self.assertTrue(first["success"])
        self.assertFalse(second["success"])
        for receipt in (first, second):
            self.assertEqual(receipt["credited_wei"], 0)
            self.assertLess(receipt["net_wei"], 0)
