import unittest
from tools.check_campaigns import verify


class CampaignTests(unittest.TestCase):
    expected = {"Vault.invariant_funds": "test/Vault.t.sol", "Mirror.invariant_funds": "test/Mirror.t.sol"}
    log = """Ran 1 test for test/Vault.t.sol:Vault
[PASS] invariant_funds() (runs: 2, calls: 8, reverts: 0)
Ran 3 tests for test/Mirror.t.sol:Mirror
[PASS] invariant_funds() (runs: 2, calls: 8, reverts: 0)"""

    def test_binds_both_contracts_even_with_same_name(self):
        self.assertEqual(verify(self.log.splitlines(), self.expected, 2, 4), 16)

    def test_incomplete_campaign(self):
        for old, new in [("runs: 2", "runs: 1"), ("calls: 8", "calls: 0"), ("reverts: 0", "reverts: 1"),
                         ("[PASS]", "[SKIP]"), ("test/Vault", "test/Other"), ("Vault.t.sol:Vault", "Mirror.t.sol:Mirror")]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                verify(self.log.replace(old, new, 1).splitlines(), self.expected, 2, 4)

    def test_no_results(self):
        with self.assertRaises(ValueError):
            verify([], {}, 2, 4)
