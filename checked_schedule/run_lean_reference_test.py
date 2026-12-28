"""Optional interoperability tests with the native wheel and public test signatures."""

from tempfile import TemporaryDirectory
import unittest

from eth_abi import decode

from tools.r19 import daily_sync
from tools.r19.sync_signer import LeanReference, TrialSigner
from .run_lean_reference import DAILY


class LeanReferenceTest(unittest.TestCase):
    def test_all_daily_votes_and_renewals(self):
        verifier = LeanReference()
        daily_sync.verify(verifier, daily_sync.FIXTURE.read_bytes(), DAILY)
        self.assertEqual(verifier.accepted, 36 + 6)

    def test_matching_and_mismatched_daily_inputs(self):
        network, ids, keys, _, days, shares, _ = decode(daily_sync.TYPES, daily_sync.FIXTURE.read_bytes())
        pin = daily_sync.key_pin(network, ids, daily_sync.FIRST, keys)
        first, second = map(daily_sync.day_hash, days[:2])
        msg = daily_sync.message(days[0][0], network, pin, bytes(32), first)
        next_msg = daily_sync.message(days[1][0], network, pin, first, second)
        signature = shares[0][:2264]
        verifier = LeanReference()
        self.assertTrue(verifier.verify(keys[0], msg, signature))
        self.assertFalse(verifier.verify(keys[1], msg, signature))
        self.assertFalse(verifier.verify(keys[0], next_msg, signature))
        self.assertFalse(verifier.verify(keys[0], msg, shares[1][:2264]))
        self.assertEqual(verifier.accepted, 1)

    def test_native_dispatch_uses_same_reservations(self):
        with TemporaryDirectory() as base:
            native = LeanReference()
            signer = TrialSigner(native, 0, 3, base)
            try:
                key = signer.public_key
                message = b"\x01" * 40
                signature = signer.sign(1, message)
                self.assertTrue(native.verify(key, message, signature))
                self.assertFalse(native.verify(key, bytes(40), signature))
                for skipped in (0, 1):
                    with self.assertRaises(ValueError):
                        signer.sign(skipped, bytes(40))
                signer.sign(3, bytes(40))
                with self.assertRaises(RuntimeError):
                    signer.sign(3, message)
                with self.assertRaises(FileExistsError):
                    TrialSigner(native, 0, 3, base)
            finally:
                signer.close()


if __name__ == "__main__":
    unittest.main()
