"""Calendar limits of both pinned v2 readers. No signatures or live networks."""

import unittest

from research.r20_native.build import Clock

from .build import HELPER, HERE, permit_for


def calendar(length, days, first=20746):
    return Clock(first, 300000, tuple((i + 1, i * 288) for i in range(length)), days)


class Permit(unittest.TestCase):
    def test_original_source(self):
        self.assertEqual(permit_for(calendar(18, 18)), (HERE / HELPER.name).read_text())

    def test_first_rule_twenty_handover(self):
        generated = permit_for(calendar(20, 21))
        self.assertIn("day < 20766 || day > 20766", generated)
        self.assertIn("rule != 20 || rule != e.rule", generated)
        self.assertIn("e.slot + 24 != slot", generated)
        self.assertIn("e.slot + 23", generated)
        self.assertIn("book.effectiveRule(e.slot)", generated)
        self.assertIn("v.length != 211", generated)
        self.assertIn("bytes4(v[:4]) != 0x0c290002", generated)

    def test_last_scheduled_day(self):
        self.assertIn("day < 20766 || day > 21110", permit_for(calendar(20, 365)))

    def test_bad_calendar(self):
        for c in [
            calendar(18, 20),
            calendar(19, 19),
            calendar(20, 20),
            calendar(20, 21, first=20747),
            Clock(20746, 30000, tuple((i + 1, i * 2880) for i in range(20)), 21),
            Clock(
                20746,
                300000,
                tuple((i + 1, i * 288) for i in range(19)) + ((20, 5480),),
                21,
            ),
            Clock(20746, 300000, ((1, 0), (20, 5472)), 21),
        ]:
            with self.subTest(c=c), self.assertRaises(ValueError):
                permit_for(c)


if __name__ == "__main__":
    unittest.main()
