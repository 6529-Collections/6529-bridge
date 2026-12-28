"""Optional native aggregation checks. All signing is confined to new lab keys."""

from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import lean_roster


class RosterTest(unittest.TestCase):
    def test_combined_proof_requires_all_six_disposable_seats(self):
        verify = lean_roster.verify_proof
        with (TemporaryDirectory() as scratch, patch.object(lean_roster, "BATCH", 3),
              patch.object(lean_roster, "verify_proof", wraps=verify) as checked):
            row, = lean_roster.measure(scratch, 6)
        self.assertEqual((row["seats"], row["added"], row["claims"]), (6, 6, 6))
        self.assertEqual(row["child_proofs"], 2)
        checked.assert_called_once()
        binding, proof, roster, message = checked.call_args.args
        self.assertEqual(len(roster), 6)
        with self.assertRaises(binding.LeanPqError):
            verify(binding, proof, roster[:-1], message)

    def test_expected_roster_must_be_distinct(self):
        key = bytes(40)
        with self.assertRaisesRegex(ValueError, "distinct seats"):
            lean_roster.verify_proof(None, b"", [key, key], bytes(40))


if __name__ == "__main__":
    unittest.main()
