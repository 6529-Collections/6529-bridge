"""Always-on checks for the published summaries. Raw signed histories are separate."""
import unittest

from .boundaries import receipt


class BoundaryTests(unittest.TestCase):
    def test_all_old_observations(self):
        data = receipt("turn")
        self.assertEqual(data["previousListSupport"], [288 * i - 8 for i in range(1, 22)])
        rosters = data["rosterCountWxf"]
        self.assertEqual(len(rosters), 22)
        for activation, day, counts, timely, late in (
            (5760, 20766, (6, 5), 116880, 21576),
            (6048, 20767, (5, 5), 94432, 23608),
        ):
            old, new = (rosters[str(i)] for i in (day - 1, day))
            self.assertEqual((old[0], new[0]), counts)
            self.assertNotEqual(old[1], new[1])
            rows = data["switches"]
            self.assertLess(rows[str(activation - 24)]["finalized"] * 8, activation - 24)
            self.assertEqual(rows[str(activation - 8)]["finalized"] * 8, activation - 24)
            self.assertEqual(rows[str(activation - 1)]["currentWeight"], timely)
            self.assertGreaterEqual(timely * 3, old[1] * 2)
            self.assertEqual(rows[str(activation)]["previousWeight"], timely + late)
            self.assertEqual(timely + late, old[1])
            self.assertEqual(rows[str(activation + 8)]["previousWeight"], new[1])

    def test_signed_clock_summary(self):
        data = receipt("action")
        self.assertEqual([t["code"] for t in data["transactionResults"]], [0, 0, 0, 8712])
        for slot in (5776, 5800):
            self.assertEqual(data["selected"][str(slot // 8)], slot + 16)
