"""Offline checks for the packed daily roster and native odd-carry openings."""

from unittest import TestCase

from finality.codec import h, word
from reader.codec import u

from . import population as pop


def row(index, weight, flag):
    return word(index) + word(10 + index // 2) + u(weight) + u(flag, 1)


class PopulationTest(TestCase):
    def test_three_rows(self):
        rows = row(0, 9, 1) + row(1, 11, 2) + row(2, 13, 0)
        view = pop.roster(2, rows)
        leaves = [
            h("ChainRosterLeaf.v1", 0, 10, 9, 1, 0),
            h("ChainRosterLeaf.v1", 1, 10, 11, 0, 1),
            h("ChainRosterLeaf.v1", 2, 11, 13, 0, 0),
        ]
        pair = h("MerkleSumNode.v1", leaves[0], 9, leaves[1], 11)
        top = h("MerkleSumNode.v1", pair, 20, leaves[2], 13)
        self.assertEqual(view.root, h("ChainRosterRoot.v1", 2, 3, top, 33, 11, 9))
        self.assertEqual(len(view.preimage), 224)
        self.assertEqual(view.prefix, [0, 9, 20, 33])
        self.assertEqual(view.path(2), pair + u(20))
        self.assertEqual(view.path(1), leaves[0] + u(9) + leaves[2] + u(13))

    def test_rows_and_proofs_are_bounded(self):
        good = row(1, 1, 0)
        for rows in (
            b"",
            good[:-1],
            good + good,
            good + row(0, 1, 2),
            row(9, 1, 3),
            row(9, 1, 4),
            row(1, 0, 1),
            good + row(2, 2**64 - 1, 0),
            good * (pop.MAX_KEYS + 1),
        ):
            with self.assertRaises(ValueError):
                pop.roster(2, rows)
        view = pop.roster(2, good)
        for index in (-1, True, 1):
            with self.assertRaises(ValueError):
                view.path(index)
        with self.assertRaises(ValueError):
            list(view.segments())

    def test_odd_segment_promotion(self):
        count = 2 * pop.CHUNK + 1
        rows = b"".join(row(i, 1, 2) for i in range(count))
        view = pop.roster(2, rows)
        first, second, last = view.segments()
        self.assertEqual([first[0], second[0], last[0]], [0, 1024, 2048])
        self.assertEqual(first[1] + second[1] + last[1], rows)
        left = pop.roster(2, first[1] + second[1]).header[2]
        self.assertEqual(last[2], left + u(2048))
        self.assertEqual(
            first[2], pop.roster(2, second[1]).header[2] + u(1024) + pop.roster(2, last[1]).header[2] + u(1)
        )
