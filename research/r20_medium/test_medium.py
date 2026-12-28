"""Small portable checks. No signed input, compiler, or chain needed."""

from unittest import TestCase

from reader.codec import blob
from research.r20_native.build import NATIVE, original

from .build import (
    ACTION,
    ANCHOR,
    TURN,
    calendar,
    dependencies,
    permit,
    roster,
    wide_proofs,
)
from .source import committee


class Window(TestCase):
    def test_committees(self):
        network = blob(
            "0xfa35b0d7cef4dc013449c58f6e5aae842bc525dfff8bcdf2a37eee859d87c89b"
        )
        cases = (
            (
                34,
                "0xbdf0e3d9e23b8113a26c10c0a0113361512216af789577b2865ddcfd1d58e652",
                "efbbbfddffffff7b",
                [58, 14, 10, 4, 63, 25, 29, 22],
            ),
            (
                35,
                "0x87ae765ecd64e430b83a41429d05fa2bf3b8274c5ac8668a82c61389ba64a995",
                "fffdfbee6fff7ffd",
                [55, 9, 18, 28, 39, 36, 57, 24],
            ),
        )
        for epoch, seed, expected, last in cases:
            groups = committee(network, epoch, blob(seed))
            self.assertEqual(len(groups), 8)
            self.assertEqual(groups[-1], last)
            self.assertEqual(
                sorted([i for group in groups for i in group]), list(range(64))
            )
            seen = sum(1 << i for group in groups[:7] for i in group)
            self.assertEqual(seen.to_bytes(8, "little").hex(), expected)
            self.assertEqual(
                (seen >> 32).bit_count() + (seen & 0xFFFFFFFF).bit_count(), 56
            )
            self.assertEqual(seen >> 63, epoch - 34)

    def test_derivation(self):
        dependencies()
        old = original(NATIVE / "NativeRoster.sol")
        v25 = roster(old)
        self.assertIn("MAX_KEYS = 32", old)
        self.assertIn("MAX_KEYS = 64", v25)
        self.assertIn("uint256[2] accountOrder", v25)
        self.assertIn("packed[i >> 5]", v25)
        self.assertIn("d.accountOrder[j >> 5]", v25)
        for pin, days, rules in ((ANCHOR, 18, 18), (ACTION, 21, 20), (TURN, 22, 20)):
            clock = calendar(pin)
            self.assertEqual((clock.days, len(clock.changes)), (days, rules))
            self.assertEqual(clock.slot_ms, 300000)
            self.assertEqual(clock.changes[1], (2, 288))
            self.assertIn("uint64[4] prior", wide_proofs(clock))
            self.assertIn("v.length > 16", wide_proofs(clock))
            self.assertIn("rule != 20", permit(clock))
            self.assertIn("e.verifierVersion != 25", permit(clock))
        with self.assertRaises(KeyError):
            calendar(bytes(32))
