import unittest

from .emissions import UNIT, scenario, split, windows
from .lifetime import cheapest, measured, price, profiles, report, rolling_year


class LifetimeTests(unittest.TestCase):
    def test_all_cold_capable_installations(self):
        data, _ = measured()
        costs = profiles(data)
        self.assertEqual(set(costs), {16, 32, 128})
        self.assertGreater(data[8]["runs"]["cold"]["callBytes"], 125000)
        self.assertEqual(report()["firstUpdateToPages"], {1: 16, 2715: 32, 8152: 128})
        for n, expected in ((1, 16), (2714, 16), (2715, 32), (6339, 32), (8151, 32), (8152, 128)):
            total, pages = cheapest(costs, n)
            self.assertEqual(pages, expected)
            for other, row in data.items():
                if other in costs and other != pages:
                    self.assertLess(total, row["setupGas"] + row["initialGas"]
                                    + n * row["runs"]["returning"]["paidGas"])

    def test_ceiling_and_service(self):
        result = report()
        limit = result["dayZeroMaxGasPriceWei"]
        self.assertEqual(limit, 7905823561)
        budget = min(windows(split(0, 0, 10, 0, 60000 * UNIT)["bridge"]))
        for rate in (limit, limit + 1):
            due = scenario(0, gas=4956290, seconds=4617, gas_price_wei=rate)["requiredPerDelivery"]
            self.assertEqual(due <= budget, rate == limit)
        for g, returning, cached, timed, share in (
            (1, 2190, 2190, 1825, 3), (5, 2190, 2190, 1825, 10),
            (20, 822, 726, 820, 35), (50, 330, 0, 330, 86),
        ):
            self.assertEqual(result["dailyReserve"][g], dict(
                returning=returning, cached=cached, returningWithoutMidnight=timed))
            self.assertEqual(result["rolling"][g]["minimumBpsAllOpenings"], share)
            due = price(4956290, 4617, g)
            self.assertEqual(rolling_year(due, share), 2190)
            self.assertLess(rolling_year(due, share - 1), 2190)
