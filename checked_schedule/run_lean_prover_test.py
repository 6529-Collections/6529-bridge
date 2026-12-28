"""Run separately with the pinned optional leanVM wheel."""

from unittest import TestCase

from tools.r19.block_readings_test import TDH_PIN
from tools.r19.sync_signer import LeanReference
from .run_lean_prover import checked_proof, source


class ProverTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = LeanReference().binding
        cls.lib.setup(2)
        cls.lib.set_low_memory(True)
        first, second, *_ = source("tdh", TDH_PIN)
        cls.claims = [(key, msg) for key, msg, _ in first]
        cls.next_claims = [(key, msg) for key, msg, _ in second]
        cls.proof = cls.lib.aggregate(xmss=first).to_bytes()

    def test_unordered_exact_set(self):
        result = checked_proof(self.lib, self.proof, list(reversed(self.claims)))
        self.assertEqual(sorted(result.xmss_claims), sorted(self.claims))

    def test_all_six_expected_for_this_epoch(self):
        with self.assertRaisesRegex(ValueError, "duplicate claims"):
            checked_proof(self.lib, self.proof, self.claims + self.claims[:1])
        for claims in [self.claims[:-1], self.next_claims, self.claims + self.next_claims]:
            with self.assertRaises(self.lib.LeanPqError):
                checked_proof(self.lib, self.proof, claims)

    def test_different_start_refused(self):
        with self.assertRaisesRegex(ValueError, "unexpected history"):
            list(source("tdh", bytes(32)))
