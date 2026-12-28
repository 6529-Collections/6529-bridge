"""Portable arithmetic controls. Actual archive checks run separately with --controls."""

from unittest import TestCase

from reader.codec import u
from tools.r19.compact import justified

from .source import PREVIOUS, SLOTS
from .votes import Finality, include, positions, weight

ROOT = bytes([1]) * 32
TARGET = bytes([2]) * 32
SOURCE = (33, ROOT)
VOTE = (34, TARGET)
TOTALS = {"w": 1200, "x": 450, "f": 600}
DAY = {"w": 6, "x": 6, "f": 0}


def start(previous=5, current=5):
    return Finality(15, (32, bytes(32)), SOURCE, (32, bytes(32)), previous, current, 32)


def rows():
    return [(None, True, False, 1)] * 256


class TestFirst(TestCase):
    def test_large_committee_and_high_bits(self):
        high = range(896, 1024)
        mask = positions(high, 1024)
        self.assertEqual(mask, ((1 << 128) - 1) << 896)
        voters = [(None, True, False, 2)] * 1024
        voters[-1] = (None, True, False, 17)
        self.assertEqual(weight(mask, voters), 271)
        for n, group in (
            (256, high),
            (1024, range(32)),
            (1024, [*range(127), 1024]),
            (1024, [*range(127), 126]),
            (1024, [*range(127), True]),
            (512, range(64)),
        ):
            with self.assertRaises(ValueError):
                positions(group, n)

    def test_strict_threshold_and_floor(self):
        self.assertFalse(justified(300, TOTALS))
        self.assertTrue(justified(301, TOTALS))
        self.assertFalse(justified(4, DAY))
        self.assertTrue(justified(5, DAY))

    def test_previous_epoch_only(self):
        # A fifth vote delivered inside T cannot change the boundary decision.
        parent = start(current=4)
        state = parent.enter(35, 1, ROOT, TARGET, DAY)
        self.assertNotEqual(state.finalized, SOURCE)
        self.assertEqual(state.previous_weight, 4)
        electorate = [(None, True, False, int(i == 0)) for i in range(256)]
        after, seen = include(
            state,
            0,
            range(32),
            electorate,
            previous=True,
            source=SOURCE,
            target=VOTE,
            expected=VOTE,
        )
        self.assertEqual(after.current_weight, 0)
        self.assertEqual(after.previous_weight, 5)
        self.assertEqual(after.finalized, state.finalized)
        self.assertEqual(seen.bit_count(), 32)
        self.assertEqual(start().enter(35, 1, ROOT, TARGET, DAY).finalized, SOURCE)

    def test_first_participation_consumed_even_without_credit(self):
        for source, target in ((VOTE, VOTE), (SOURCE, SOURCE)):
            state = start(current=0)
            after, seen = include(
                state,
                0,
                range(32),
                rows(),
                previous=False,
                source=source,
                target=target,
                expected=VOTE,
            )
            self.assertEqual(after, state)
            again, seen = include(
                after,
                seen,
                range(32),
                rows(),
                previous=False,
                source=SOURCE,
                target=VOTE,
                expected=VOTE,
            )
            self.assertEqual(again.current_weight, 0)
            self.assertEqual(seen.bit_count(), 32)

    def test_overlap_and_inactive(self):
        roster = rows()
        roster[228] = (None, False, False, 5)
        roster[229] = (None, False, True, 6)
        selected = positions(range(224, 256))
        self.assertEqual(weight(selected, roster), 30)
        after, seen = include(
            start(current=0),
            1 << 255,
            range(224, 256),
            roster,
            previous=False,
            source=SOURCE,
            target=VOTE,
            expected=VOTE,
        )
        self.assertEqual(after.current_weight, 29)
        self.assertEqual(seen, selected)
        with self.assertRaises(ValueError):
            positions([*range(31), 0])

    def test_finality_codec(self):
        raw = (
            b"\x0f"
            + u(32)
            + bytes(32)
            + u(33)
            + ROOT
            + u(32)
            + bytes(32)
            + u(5)
            + u(5)
            + u(32)
        )
        self.assertEqual(Finality.read(raw), start())
        for wrong in (raw[:-1], b"\x10" + raw[1:], raw + bytes(1)):
            with self.assertRaises(ValueError):
                Finality.read(wrong)

    def test_filtered_route(self):
        self.assertEqual(len(SLOTS), 22)
        self.assertEqual(PREVIOUS[6024], 5736)
        self.assertEqual(PREVIOUS[6064], 6024)
        with self.assertRaisesRegex(ValueError, "unsupported day"):
            start().enter(36, 1, ROOT, TARGET, DAY)
