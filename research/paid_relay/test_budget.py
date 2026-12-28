import unittest

from .budget import deadline, durations, price, simulate, study
from .emissions import UNIT


class BudgetTests(unittest.TestCase):
    def test_six_per_day_and_price_choice(self):
        data = study()
        self.assertEqual(data["seconds"], dict(range=4295, choice=8072, cached=8072))
        day = data["dayZero"]
        self.assertEqual(day["1"]["range"]["requiredBpsBeforeReserveLimit"], 2)
        self.assertEqual(day["1"]["choice"]["requiredBpsBeforeReserveLimit"], 3)
        self.assertEqual(day["5"]["cached"]["requiredBpsBeforeReserveLimit"], 8)
        for profile in data["gas"]:
            for row in day.values():
                self.assertEqual(row[profile]["requiredDaily"], row[profile]["requiredPerDelivery"] * 6)
        self.assertLess(day["1"]["range"]["requiredDaily"], day["1"]["cached"]["requiredDaily"])
        self.assertGreater(day["5"]["range"]["requiredDaily"], day["5"]["cached"]["requiredDaily"])
        for key, annual in data["service"].items():
            for profile, result in annual.items():
                with self.subTest(key=key, profile=profile):
                    self.assertEqual(result["funded"], result["spent"] + result["balance"])
                    self.assertEqual(result["missed"] + result["paid"], 2190)
                    self.assertLessEqual(result["balance"], 60000 * UNIT)
                    if key == "ordinary":
                        self.assertEqual(result["missed"], 0)
                    if key == "expensive":
                        self.assertEqual(result["paid"], 0)

    def test_window_includes_bidding_and_delivery(self):
        timing = study()["timing"]
        self.assertTrue(all(v["fits"] for v in timing["fresh"].values()))
        self.assertFalse(timing["scheduled304"]["cached"]["fits"])
        self.assertEqual(timing["scheduled304"]["range"]["slack"], 145)
        self.assertTrue(timing["scheduled304"]["range"]["fits"])
        self.assertFalse(any(v["fits"] for v in timing["urgent304"].values()))
        self.assertFalse(deadline(4295, 4655)["fits"])
        self.assertTrue(deadline(4295, 4656)["fits"])

    def test_no_issue_and_high_gas(self):
        seconds = durations()
        for inputs in (dict(bps=0), dict(cap=0), dict(bps=1, cap=6)):
            rows = simulate(start=0, days=20, rates=[1], seconds=seconds, **inputs)
            self.assertTrue(all(r["paid"] == 0 for r in rows.values()))
        for gwei in (1, 5, 20):
            for profile in seconds:
                a = price(0, gwei, 100_000, seconds, profile)
                b = price(1461, gwei, 100_000, seconds, profile)
                self.assertEqual(a["requiredDaily"], b["requiredDaily"])
                self.assertGreater(b["requiredBpsBeforeReserveLimit"], a["requiredBpsBeforeReserveLimit"])
