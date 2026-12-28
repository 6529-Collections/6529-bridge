"""Portable framing and width controls without a signed archive or node."""

from unittest import TestCase

from reader.codec import u
from research.r20_medium.build import SIZES

from .build import dependencies
from .source import CLOCK, grouped, mask


class Controls(TestCase):
    def test_mask(self):
        selected = {0, 31, 32, 63}
        bits = mask(u(8, 4) + bytes.fromhex("0100008001000080"))
        self.assertEqual(bits, sum(1 << i for i in selected))
        with self.assertRaisesRegex(ValueError, "participation framing"):
            mask(u(8, 4) + bytes(4))

    def test_group(self):
        # Only committee framing. These bytes cannot establish a block.
        slot = 280
        prefix = (
            bytes(422)
            + bytes.fromhex("41020001")
            + u(1, 4)
            + u(3, 2)
            + u(1, 4)
            + u(270, 4)
        )
        counts = u(1, 2) * 8
        group = prefix + u(slot - 1) + bytes(144) + u(1, 2) + u(8, 4)
        grouped(group + counts + bytes(96), slot)
        for wrong in (counts[:-2] + bytes(2), counts[2:], u(2, 2) + counts[2:]):
            with self.assertRaisesRegex(ValueError, "wrong native counts"):
                grouped(group + wrong + bytes(96), slot)

    def test_calendar(self):
        dependencies()
        self.assertEqual(CLOCK.days, 22)
        self.assertEqual(CLOCK.slots, 288)
        self.assertEqual(CLOCK.changes[-1], (20, 5472))
        self.assertEqual(len(SIZES), 3)
