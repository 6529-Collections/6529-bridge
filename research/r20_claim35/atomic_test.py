"""Application policy clock arithmetic and opt-in deployment checks."""

from dataclasses import replace
from unittest import TestCase

from .atomic import budgets
from .atomic_build import PROFILES, compile_readers

BOUNDARY = 1_794_182_400_000
SOURCE = BOUNDARY + 91_200_000


class PolicyTest(TestCase):
    def test_receipt_margins(self):
        now = SOURCE + 6_661_000
        limits = budgets(SOURCE, BOUNDARY, now)
        self.assertEqual(limits["short"]["blockMarginMs"], 539_000)
        self.assertEqual(limits["short"]["exportMarginMs"], 239_000)
        self.assertEqual(limits["short"]["smallerMarginMs"], 239_000)
        self.assertEqual(limits["long"]["smallerMarginMs"], 539_000)

    def test_expiry_is_inclusive(self):
        for name, cutoff in (
            ("short", BOUNDARY + 98_100_000),
            ("long", SOURCE + 7_200_000),
        ):
            for offset in (-1, 0, 1):
                current = budgets(SOURCE, BOUNDARY, cutoff + offset)[name]
                self.assertEqual(current["smallerMarginMs"], -offset)

    def test_no_future_source_or_boundary(self):
        for source, day, now in (
            (SOURCE, BOUNDARY, SOURCE - 1),
            (SOURCE, SOURCE + 1, SOURCE + 2),
        ):
            with self.assertRaisesRegex(ValueError, "clock order"):
                budgets(source, day, now)

    def test_explicit_context(self):
        for profile in PROFILES.values():
            for edited in (
                replace(profile, version=0),
                replace(profile, modules="0" * 64),
                replace(profile, seats=256 if profile.seats == 1024 else 1024),
                replace(profile, bootstrap="0x" + "0" * 64),
            ):
                with self.assertRaisesRegex(ValueError, "unapproved"):
                    compile_readers(edited)
