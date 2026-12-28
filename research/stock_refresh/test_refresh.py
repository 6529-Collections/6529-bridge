"""Check timing and authority selection without the sealed native archives."""

import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from . import producer
from .audit import audit
from .producer import DAYS, EXPECTED, SLICES, SLOTS, START, choose, sealed
from .replay import BLOCK_SECONDS, BUILD_SECONDS, projected


class SelectionTests(unittest.TestCase):
    def test_fixed_windows(self):
        self.assertEqual(list(SLICES), list(SLOTS))
        previous = 0
        last = (min(SLOTS) - START) * 30
        for slot, (lo, hi) in SLICES.items():
            self.assertEqual(lo, previous)
            self.assertLess(lo, hi)
            begin = (slot - START) * 30
            self.assertLessEqual(last, begin)
            last = begin + BUILD_SECONDS + (hi - lo) * BLOCK_SECONDS
            previous = hi
        self.assertEqual(previous, DAYS)
        self.assertEqual(last + BLOCK_SECONDS, 2676)
        with self.assertRaises(ValueError):
            sealed(max(SLOTS) + 1)

    def test_use_the_most_recent_supported_point(self):
        cur = max(EXPECTED) + 1
        source = SimpleNamespace(
            index=SimpleNamespace(tip={"finalizedEpoch": cur}, pin=sealed(max(SLOTS))),
            records={e: e for e in range(cur - 3, cur + 1)},
        )

        def assess(_source, record, _day):
            if record == cur:
                return {"result": "end-of-prefix"}
            return {"result": "eligible", "supportSlot": max(SLOTS)}

        with (
            patch.object(producer, "assess", assess),
            patch.object(producer, "terminal", return_value="supported") as done,
        ):
            selection, details = choose(source, "local")
            self.assertEqual(selection, "supported")
            self.assertEqual(details, [[cur, "end-of-prefix"], [cur - 1, "eligible"]])
            done.assert_called_once_with(source, "local", epoch=cur - 1)

    def test_wait_for_a_supporting_observation(self):
        source = SimpleNamespace(
            index=SimpleNamespace(
                tip={"finalizedEpoch": START // 8}, pin=sealed(START)
            ),
            records={START // 8: 0},
        )
        with patch.object(producer, "assess", return_value={"result": "end-of-prefix"}):
            self.assertIsNone(choose(source, {})[0])
        future = {"result": "eligible", "supportSlot": START + 1}
        with (
            patch.object(producer, "assess", return_value=future),
            self.assertRaisesRegex(ValueError, "future support"),
        ):
            choose(source, {})

    def test_inclusion_is_earlier_than_observation(self):
        early, mid, late = [projected(i * 720000, 2676) for i in range(3)]
        self.assertEqual(early["ageAtInclusionMs"], 2676000)
        self.assertEqual(late["ageAtObservationMs"], 2285743)
        self.assertFalse(early["withinMinutes"]["60"])
        self.assertTrue(mid["withinMinutes"]["60"])
        self.assertFalse(mid["withinMinutes"]["45"])
        self.assertTrue(late["withinMinutes"]["45"])
        self.assertFalse(late["withinMinutes"]["30"])
        with self.assertRaisesRegex(ValueError, "future checkpoint"):
            projected(1001, 1)


@unittest.skipUnless(
    os.getenv("REFRESH_WORK") and os.getenv("REFRESH_BASE"),
    "requires a complete private replay",
)
class RetainedTests(unittest.TestCase):
    def test_full_recovery(self):
        result = audit(
            Path(os.environ["REFRESH_WORK"]), Path(os.environ["REFRESH_BASE"])
        )
        self.assertEqual(result["receipts"]["count"], 371)
        self.assertEqual(
            result["receipts"]["orderedSha256"],
            "e63f9f26df073e475ad2b3105c41047a7020d818e730921a550d1fa08bff87f8",
        )
        self.assertEqual(result["acceptedEpoch"], 131406)
        self.assertEqual(result["success"]["gas"], 2313538287)
        self.assertEqual(result["preparations"]["inputBytes"], 15626036)
        self.assertEqual(result["refused"]["gas"], 3983830)
