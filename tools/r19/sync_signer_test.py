"""Lifecycle checks with a stand-in for the expensive reference operations."""

from concurrent.futures import ThreadPoolExecutor
import copy
from pathlib import Path
import pickle
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from .sync_signer import TrialSigner, _Reference, reference


MESSAGE = bytes(40)


def keygen(seed, first, last):
    if type(seed) is not bytes or len(seed) != 32:
        raise ValueError("expected fresh 32-byte seed")
    return bytes(40), object()


class SignerTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.log = self.root / "reservations.txt"
        self.xmss = Mock(spec=_Reference)
        self.xmss.keygen_range = keygen
        self.xmss.verify = Mock(return_value=True)
        self.xmss.sign = Mock(side_effect=self.recorded_first)
        self.signer = TrialSigner(self.xmss, 0, 3, self.root)

    def recorded_first(self, key, leaf, message):
        self.assertTrue(self.log.read_bytes().endswith(f"reserve {leaf}\n".encode()))
        return leaf.to_bytes(4, "big") + bytes(2260)

    def test_unrecognized_file_never_executes(self):
        path = self.root / "xmss.py"
        path.write_bytes(b"raise AssertionError")
        with self.assertRaises(ValueError):
            reference(path)

    def test_range_message_skip_and_retirement(self):
        for first, last in [(-1, 1), (3, 2), (0, 64), (2**32, 2**32), (False, 1), (1, 2), (0, 2), (0, -1)]:
            with self.assertRaises(ValueError):
                TrialSigner(self.xmss, first, last, self.root / "bad")
        for leaf, message in [(True, MESSAGE), (4, MESSAGE), (0, b""), (0, bytearray(40))]:
            with self.assertRaises(ValueError):
                self.signer.sign(leaf, message)
        self.signer.sign(2, MESSAGE)
        for leaf in [0, 1, 2]:
            with self.assertRaises(ValueError):
                self.signer.sign(leaf, MESSAGE)
        self.signer.sign(3, MESSAGE)
        self.assertTrue(self.log.read_bytes().endswith(b"retired\n"))
        with self.assertRaises(RuntimeError):
            self.signer.sign(3, MESSAGE)
        self.assertEqual(self.xmss.sign.call_count, 2)
        self.assertEqual(self.xmss.verify.call_count, 2)

    def test_concurrent_duplicate(self):
        def attempt(_):
            try:
                self.signer.sign(1, MESSAGE)
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(attempt, range(24))), 1)
        self.xmss.sign.assert_called_once()

    def test_journal_rollback_retires_even_if_repaired(self):
        before = self.log.read_bytes()
        self.signer.sign(0, MESSAGE)
        after = self.log.read_bytes()
        self.log.write_bytes(before)
        with self.assertRaises(RuntimeError):
            self.signer.sign(1, MESSAGE)
        self.log.write_bytes(after)
        with self.assertRaises(RuntimeError):
            self.signer.sign(1, MESSAGE)
        self.xmss.sign.assert_called_once()

    def test_journal_changed_during_signing(self):
        def verify(*_):
            self.log.write_bytes(b"changed\n")
            return True

        self.xmss.verify.side_effect = verify
        with self.assertRaises(RuntimeError):
            self.signer.sign(0, MESSAGE)
        with self.assertRaises(RuntimeError):
            self.signer.sign(1, MESSAGE)
        self.xmss.sign.assert_called_once()

    def test_failed_flush_cannot_reach_signer(self):
        with patch("os.fsync", side_effect=OSError), self.assertRaises(OSError):
            self.signer.sign(0, MESSAGE)
        with self.assertRaises(RuntimeError):
            self.signer.sign(1, MESSAGE)
        self.xmss.sign.assert_not_called()

    def test_interrupted_reservation_never_retries(self):
        self.xmss.sign.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.signer.sign(0, MESSAGE)
        with self.assertRaises(RuntimeError):
            self.signer.sign(0, MESSAGE)
        self.xmss.sign.assert_called_once()

    def test_failed_verification_retires(self):
        self.xmss.verify.return_value = False
        with self.assertRaises(RuntimeError):
            self.signer.sign(0, MESSAGE)
        with self.assertRaises(RuntimeError):
            self.signer.sign(1, MESSAGE)
        self.xmss.sign.assert_called_once()

    def test_signature_must_name_reserved_leaf(self):
        self.xmss.sign.side_effect = None
        self.xmss.sign.return_value = bytes(2264)
        with self.assertRaises(RuntimeError):
            self.signer.sign(1, MESSAGE)
        self.xmss.verify.assert_not_called()
        with self.assertRaises(RuntimeError):
            self.signer.sign(2, MESSAGE)

    def test_cannot_copy_or_reopen(self):
        for operation in [copy.copy, copy.deepcopy, pickle.dumps]:
            with self.assertRaises(TypeError):
                operation(self.signer)
        with patch("os.getpid", return_value=-1), self.assertRaises(RuntimeError):
            self.signer.sign(0, MESSAGE)
        with patch("os.getpid", return_value=-1), self.assertRaises(RuntimeError):
            self.signer.close()
        self.signer.close()
        self.signer.close()
        with self.assertRaises(RuntimeError):
            self.signer.sign(0, MESSAGE)
        with self.assertRaises(FileExistsError):
            TrialSigner(self.xmss, 0, 3, self.root)
        self.xmss.sign.assert_not_called()
