"""Always-on checks for the published summaries. Raw signed histories are separate."""
import unittest

from .boundaries import receipt


def quorum(support, total):
    return support * 3 > total * 2


class BoundaryTests(unittest.TestCase):
    def test_strict_threshold(self):
        self.assertFalse(quorum(2, 3))
        self.assertTrue(quorum(3, 4))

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
            self.assertTrue(quorum(timely, old[1]))
            self.assertEqual(rows[str(activation)]["previousWeight"], timely + late)
            self.assertEqual(timely + late, old[1])
            self.assertEqual(rows[str(activation + 8)]["previousWeight"], new[1])

    def test_signed_clock_summary(self):
        data = receipt("action")
        rows = data["transactionResults"]
        fields = ("slot", "nonce", "operation", "code", "detail", "ruUsed", "feePaid")
        self.assertEqual([tuple(row[k] for k in fields) for row in rows], [
            (5768, 0, 264, 0, 0, 212350, "4281950000000000"),
            (5769, 1, 265, 0, 0, 880608, "16538336000000000"),
            (5770, 2, 268, 0, 0, 148100, "2984900000000000"),
            (5771, 3, 268, 8712, 65536, 107400, "2293000000000000"),
        ])
        self.assertEqual(sum(int(row["feePaid"]) for row in rows), 26_098_186_000_000_000)
        for slot in (5776, 5800):
            self.assertEqual(data["selected"][str(slot // 8)], slot + 16)
