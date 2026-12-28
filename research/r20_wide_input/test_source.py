"""Offline controls use only deterministic bytes, without a signature or an archive."""

from unittest import TestCase

from reader.codec import u
from research.r20_medium.source import committee as committee64
from tools.r19.scale_roster import permutation

from .source import CLOCK, check_vote, committee, grouped, mask, pins, trial_for, width


def group(slot, count, *, votes=1, units=None, duty=None):
    if units is None:
        units = u(1, 2) * count
    item = (
        u(slot - 1 if duty is None else duty)
        + bytes(144)
        + u(1, 2)
        + u(count, 4)
        + units
        + bytes(96)
    )
    return (
        bytes(422)
        + bytes.fromhex("41020001")
        + u(1, 4)
        + u(3, 2)
        + u(votes, 4)
        + (u(len(item), 4) + item) * votes
    )


class Controls(TestCase):
    def test_only_pinned_sizes(self):
        self.assertEqual(CLOCK.changes[-1], (20, 5472))
        self.assertEqual(CLOCK.slots, 288)
        self.assertEqual(pins(), pins(256))
        self.assertNotEqual(pins(64)["bootstrap"], pins(256)["bootstrap"])
        for seats in (0, 32, 63, 65, 128, 255, 257, 64.0, True):
            with self.assertRaisesRegex(ValueError, "unsupported roster"):
                width(seats)

    def test_seal_routing(self):
        for seats in (64, 256):
            self.assertEqual(trial_for(pins(seats)["closed"]), (seats, pins(seats)))
        for wrong in (None, "", pins(64)["profile"], pins(256)["bootstrap"]):
            with self.assertRaisesRegex(ValueError, "unrecognized trial seal"):
                trial_for(wrong)

    def test_duty_positions(self):
        network, seed = bytes(range(32)), bytes(range(32, 64))
        for epoch in (0, 35, 359):
            self.assertEqual(
                committee(network, epoch, seed, 64), committee64(network, epoch, seed)
            )
            for seats in (64, 256):
                groups = committee(network, epoch, seed, seats)
                self.assertEqual([len(g) for g in groups], [seats // 8] * 8)
                order = tuple(i for g in groups for i in g)
                self.assertEqual(order, permutation(network, seats, epoch, seed))
                self.assertEqual(sorted(order), list(range(seats)))

    def test_little_endian_masks(self):
        for seats in (64, 256):
            n = seats // 8
            raw = bytes.fromhex("0100008001000080") * (seats // 64)
            selected = [i for i in range(seats) if i % 32 in (0, 31)]
            self.assertEqual(mask(u(n, 4) + raw, seats), sum(1 << j for j in selected))
            for wrong in (u(n, 4) + raw[:-1], u(n, 4) + raw + b"\0", u(n + 1, 4) + raw):
                with self.assertRaisesRegex(ValueError, "participation framing"):
                    mask(wrong, seats)

    def test_full_prior_slot_once(self):
        slot = 5760
        for seats in (64, 256):
            n = seats // 8
            incoming = group(slot, n)
            self.assertEqual(grouped(incoming, slot, seats)[:8], u(5759))
            for altered in (
                group(slot, n, votes=2),
                group(slot, n, duty=slot),
                group(slot, n - 1),
                group(slot, n + 1),
                group(slot, n, units=u(1, 2) * (n - 2) + u(2, 2) + u(0, 2)),
                incoming[:-1],
                incoming + bytes(1),
            ):
                with self.assertRaises(ValueError):
                    grouped(altered, slot, seats)

    def test_midnight_uses_old_duty(self):
        parent, old, new = (bytes([i]) * 32 for i in (1, 2, 3))
        checkpoints = {718: bytes([4]) * 32, 719: bytes([5]) * 32}
        vote = (
            u(5759)
            + parent
            + u(718)
            + checkpoints[718]
            + u(719)
            + checkpoints[719]
            + old
        )
        check_vote(vote, 5760, parent, checkpoints, old)
        with self.assertRaises(ValueError):
            check_vote(vote, 5760, parent, checkpoints, new)
        for j in (8, 40, 48, 80, 88, 120):
            wrong = bytearray(vote)
            wrong[j] ^= 1
            with self.assertRaises(ValueError):
                check_vote(wrong, 5760, parent, checkpoints, old)

    def test_wrong_width(self):
        with self.assertRaises(ValueError):
            grouped(group(6048, 32), 6048, 64)
        with self.assertRaises(ValueError):
            grouped(group(6048, 8), 6048, 256)
        with self.assertRaises(ValueError):
            mask(u(8, 4) + bytes(8), 256)
        with self.assertRaises(ValueError):
            mask(u(32, 4) + bytes(32), 64)
