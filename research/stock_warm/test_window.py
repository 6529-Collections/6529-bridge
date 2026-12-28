"""Do not substitute delivery for Ethereum finality or verified observations."""

import os
import unittest
from pathlib import Path

from research.stock_refresh.producer import DAYS, EXPECTED, START
from research.stock_refresh.replay import BLOCK_SECONDS, BUILD_SECONDS, MIDNIGHT

from .audit import ORDERED, audit
from .prepare import CUT, PRELUDE
from .window import age, clocks


class Limits(unittest.TestCase):
    def test_preparations_are_ready_before_the_new_day(self):
        self.assertEqual(START - CUT.slot, 160)
        self.assertEqual(PRELUDE + BUILD_SECONDS + DAYS * BLOCK_SECONDS, MIDNIGHT - 300)

    def test_previous_measurements_at_the_three_cuts(self):
        for i, e in enumerate(EXPECTED):
            t = (MIDNIGHT + 720 * i) * 1000
            checks = clocks(e, START + 24 * (i + 1), t)
            self.assertEqual(
                [x["receiptMs"] for x in checks], [732000, 744000, 756000, 780000]
            )
            self.assertEqual(
                [x["fitsFinality"] for x in checks], [True, True, False, False]
            )
            self.assertTrue(all(not x["fitsChecked"] for x in checks))
            self.assertEqual(checks[0]["checkedHeadroomMs"], -5141)
            self.assertEqual(checks[0]["finalityHeadroomMs"], 18257)
            self.assertEqual(checks[1]["finalityHeadroomMs"], 6257)

    def test_misaligned_or_incomplete_clocks(self):
        native = MIDNIGHT * 1000
        for bad in (native - 1, native + 1, native + 720000, None, True):
            with self.assertRaises(ValueError):
                age(START + 24, bad, MIDNIGHT + 732)
        for bad in (MIDNIGHT, MIDNIGHT + 720, MIDNIGHT + 731, 1.2, False):
            with self.assertRaises(ValueError):
                age(START + 24, native, bad)

    def test_omit_or_change_required_support(self):
        for k in (0, 8, 16, 23, 32, 48):
            with self.assertRaises(ValueError):
                clocks(START // 8, START + k, MIDNIGHT * 1000)


@unittest.skipUnless(
    os.getenv("WARM_AUDIT_ROOT"), "requires the private sealed Y rehearsal"
)
class Evidence(unittest.TestCase):
    def test_all_publications(self):
        root = Path(os.environ["WARM_AUDIT_ROOT"])
        result = audit(
            root / "stock-warm/review01",
            root / "stock-recovery/day365",
            root / "stock-warm/reviewplan",
            root / "stock-tail/review01",
            root / "stock-retarget-inputs",
        )
        self.assertEqual(
            result, {"base": 368, "cases": 12, "attempts": 36, "digest": ORDERED}
        )
