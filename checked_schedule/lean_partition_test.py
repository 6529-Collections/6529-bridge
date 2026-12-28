"""Functional checks for a fixed list of supplemental key/message claims."""

from unittest import TestCase

from tools.r19.block_readings_test import TDH_PIN
from tools.r19.sync_signer import LeanReference
from .lean_partition import compare
from .run_lean_prover import source


class PartitionTest(TestCase):
    def test_same_four_votes_verified_under_three_batch_sizes(self):
        binding = LeanReference().binding
        binding.setup(2)
        binding.set_low_memory(True)
        first, second, *_ = source("tdh", TDH_PIN)
        results = list(compare(binding, first, 4))
        self.assertEqual([0, 2, 4], [row["child_proofs"] for row in results])
        self.assertEqual([4, 2, 1], [row["batch"] for row in results])
        self.assertEqual({9056}, {row["raw_bytes"] for row in results})
        self.assertEqual({320}, {row["claim_bytes"] for row in results})
        for row in results:
            self.assertEqual(row["headroom"], 2**24 - 15000 - 64 * row["proof_bytes"])
        with self.assertRaisesRegex(ValueError, "one duty"):
            list(compare(binding, first[:3] + second[:1], 4))
        with self.assertRaisesRegex(ValueError, "insufficient prefix"):
            list(compare(binding, first, 4096))
