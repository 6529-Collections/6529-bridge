"""Selector isolation and historical eligibility controls. No block archive required."""

from unittest import TestCase

from research.stock_index import Pin

from .membership import masks, remap
from .origins import Y, Z, origin
from .reader import START, Reader
from .select import DAY, plan
from .test_selection import synthetic


def roster(*keys):
    return {"entries": [{"keyId": key} for key in keys]}


class Membership(TestCase):
    def test_only_explicit_genesis(self):
        self.assertEqual(START, Y.start)
        self.assertEqual((origin("y"), origin("z")), (Y, Z))
        for field in ("start", "inputs", "bootstrap", "manifest", "release"):
            self.assertNotEqual(getattr(Y, field), getattr(Z, field))
        for profile in ("", "Y", "other", None):
            with self.assertRaisesRegex(ValueError, "unsupported stock profile"):
                origin(profile)
        for requested, pin in (
            ("z", Pin(72, "a" * 64)),
            ("y", Pin(72, "b" * 64, profile="z")),
        ):
            with self.assertRaisesRegex(ValueError, "different stock profile"):
                Reader._check_profile(requested, pin)
        with self.assertRaises(ValueError):
            Reader._check_profile("z", Pin(19 * DAY + 73, "a" * 64, profile="z"))

    def test_release_must_match_selected_origin(self):
        source = synthetic()
        source.stock_profile = "z"
        with self.assertRaisesRegex(ValueError, "wrong stock schedule"):
            plan(source, 1)
        source.start = (*source.start[:3], Z.release, *source.start[4:])
        self.assertIsNone(plan(source, 1)["stop"])
        source.stock_profile = "y"
        with self.assertRaisesRegex(ValueError, "wrong stock schedule"):
            plan(source, 1)

    def test_cross_day_key_order(self):
        old, new = roster(1, 2, 3, 4, 5, 6), roster(1, 3, 4, 5, 6)
        self.assertEqual(remap(old, new, 61), 31)
        self.assertEqual(remap(old, new, 2), 0)
        self.assertEqual(remap(old, old, 61), 61)
        with self.assertRaisesRegex(ValueError, "outside historical roster"):
            remap(new, old, 32)
        # Key 2 retired and no current position may inherit its bit.
        history = [remap(old, new, 1 << i) for i in range(5)] + [remap(new, new, 16)]
        self.assertEqual(masks(history), [7, 14, 30])
        with self.assertRaisesRegex(ValueError, "T-7 through T-2"):
            masks(history[:-1])
