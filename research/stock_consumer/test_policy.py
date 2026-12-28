import unittest

from .policy import DAY_MS, MAX_AGE, evaluate, screen


class PolicyTests(unittest.TestCase):
    def test_publication_windows(self):
        stamp = 21111 * DAY_MS
        for wait, margin in ((12, 18257), (24, 6257), (36, -5743), (60, -29743)):
            age = 720000 + 1000 * wait + 1049743
            self.assertEqual(MAX_AGE - age, margin)
            self.assertEqual(
                screen(stamp + age, stamp, 21110, 1, 1, 1)["allowed"], wait in (12, 24)
            )
            self.assertFalse(
                screen(stamp + age + 23398, stamp, 21110, 1, 1, 1)["allowed"]
            )

    def test_entire_native_day(self):
        for offset in (0, 1, DAY_MS - 1):
            at = 20 * DAY_MS + offset
            self.assertTrue(screen(at + MAX_AGE, at, 19, 1, 1, 1)["allowed"])
            self.assertFalse(screen(at + MAX_AGE + 1, at, 19, 1, 1, 1)["allowed"])
            self.assertFalse(screen(at, at, 19, 1, 1, 0)["allowed"])
            self.assertFalse(screen(at, at, 19, 1, 2, 1)["allowed"])
            self.assertTrue(screen(at, at, 20, 1, 1, 0)["allowed"])

    def test_age_fits_before_readout(self):
        at = 20 * DAY_MS
        record = {"nativeMs": at, "day": 19, "walletTDH": 1, "identityTDH": 100}
        timing = {"receiptMs": 732000, "finalityMs": 1781743, "checkedMs": 1805141}
        results = evaluate(record, at // 1000 + 732, timing)
        self.assertTrue(results["finality"]["allowed"])
        self.assertFalse(results["checked"]["allowed"])
        self.assertFalse(results["requiresTwo"]["allowed"])
        self.assertFalse(results["requiresSameDay"]["allowed"])
        with self.assertRaises(ValueError):
            evaluate(record, at // 1000 + 731, timing)

    def test_future_or_invalid(self):
        t = 20 * DAY_MS
        for index, value in [
            (0, t - 1),
            (1, 0),
            (2, 21),
            (2, 0),
            (3, True),
            (3, -1),
            (4, 0),
            (5, -1),
            (6, 0),
        ]:
            args = [t, t, 19, 1, 1, 1, MAX_AGE]
            args[index] = value
            with self.subTest(index=index, value=value), self.assertRaises(ValueError):
                screen(*args)
