"""Exercise the local cost comparison without launching an EVM."""

import itertools
from unittest import TestCase

from .daily_cost import SIZE, smallest_quorum, subset


class CostTests(TestCase):
    def test_strict_weight_and_stable_ties(self):
        self.assertEqual(smallest_quorum((1, 1, 1, 1, 1, 1)), 31)
        self.assertEqual(smallest_quorum((1, 1, 1, 1, 2, 6)), 49)
        self.assertEqual(smallest_quorum((1, 1, 1, 1, 1, 11)), 32)
        for weights in [(1, 2, 3, 4, 5, 6), (50, 5, 30, 1, 1, 8), (1, 1, 1, 1, 1, 1)]:
            mask = smallest_quorum(weights)
            weight = sum(w for i, w in enumerate(weights) if mask >> i & 1)
            self.assertGreater(weight * 3, sum(weights) * 2)
            for group in itertools.combinations(weights, mask.bit_count() - 1):
                self.assertLessEqual(sum(group) * 3, sum(weights) * 2)

    def test_emit_in_original_order(self):
        records = [bytes([i]) * SIZE for i in range(6)]
        full = b"".join(records)
        self.assertEqual(subset(full, 63), full)
        self.assertEqual(subset(full, 41), records[0] + records[3] + records[5])
        for mask in (True, 0, -1, 64):
            with self.assertRaises(ValueError):
                subset(full, mask)
        with self.assertRaises(ValueError):
            subset(full[1:], 31)
        for weights in ((), (1, 2, 3, 4, 5, 0), (1, 2, 3, 4, 5, False)):
            with self.assertRaises(ValueError):
                smallest_quorum(weights)
