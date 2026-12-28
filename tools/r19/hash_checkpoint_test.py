"""Local checkpoint scope, weight and restart checks. No Ethereum connection."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import hash_checkpoint as shadow
from .sepolia import HISTORY, raw


class HashCheckpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        history = json.loads(HISTORY.read_bytes())
        cls.roster = history["rosters"][0]
        cls.entries = cls.roster["entries"]
        cls.keys = [shadow.key("r19-shadow-" + raw(e["keyId"]).hex())[0] for e in cls.entries]
        cls.row, cls.tip = history["blocks"][4], history["blocks"][12]
        cls.record = ((218).to_bytes(8, "big") + ((20769 * 24 + 436) * 3600000).to_bytes(8, "big")
                      + b"".join(raw(cls.row[k]) for k in ("root", "header", "state")))

    def test_checkpoint_domain(self):
        expected = "89c7d1c64ce0301a230616f60c150b47d18a89f12d085c95acf253332250f9a6"
        digest = shadow.message(self.record, self.row, self.tip, self.roster)
        self.assertEqual(digest.hex(), expected)
        with patch.object(shadow, "CHAIN", 1):
            self.assertNotEqual(shadow.message(self.record, self.row, self.tip, self.roster), digest)

    def test_partial_or_wrong_history(self):
        for changed in (self.record[:-1], bytes(len(self.record)), self.record + b"x"):
            with self.assertRaises(ValueError):
                shadow.message(changed, self.row, self.tip, self.roster)
        for tip in (dict(self.tip, slot=443), dict(self.tip, finalizedEpoch=217),
                    dict(self.tip, finalizedRoot="00" * 32)):
            with self.assertRaises(ValueError):
                shadow.message(self.record, self.row, tip, self.roster)
        with self.assertRaises(ValueError):
            shadow.message(self.record, self.row, self.tip, dict(self.roster, root="00" * 32))

    def test_changed_registration(self):
        shadow.registry(self.entries, self.keys)
        for keys in (self.keys[::-1], self.keys[:5], self.keys[:5] + self.keys[:1]):
            with self.assertRaises(ValueError):
                shadow.registry(self.entries, keys)
        for changes in (dict(active=False), dict(weight=90001), dict(keyId=self.entries[1]["keyId"])):
            with self.assertRaises(ValueError):
                shadow.registry([dict(self.entries[0], **changes)] + self.entries[1:], self.keys)

    @patch.object(shadow, "signature")
    def test_weight_only(self, verify_signature):
        # Isolate the seat arithmetic. Real signatures are checked in the full rehearsal.
        def seats(indices):
            return shadow.verify(self.entries, self.keys, bytes(32), [(i, b"x") for i in indices])
        self.assertEqual(seats((0, 1, 2, 3, 5)), (47, b"xxxxx"))
        self.assertEqual(verify_signature.call_count, 5)
        for indices in ((), range(4), (0, 1, 2, 3, 3), (1, 0, 2, 3, 4), (0, 1, 2, 3, 6)):
            with self.assertRaises(ValueError):
                seats(indices)

    def test_no_signature_fallback(self):
        with self.assertRaises(ValueError):
            shadow.verify(self.entries, self.keys, bytes(32), [(i, b"") for i in range(5)])

    def test_resume_and_conflict(self):
        with TemporaryDirectory() as tmp:
            journal = Path(tmp) / "reserved"
            shadow.reserve(journal, bytes(32))
            shadow.reserve(journal, bytes(32))
            with self.assertRaises(ValueError):
                shadow.reserve(journal, b"a" * 32)
            self.assertEqual(journal.read_bytes(), bytes(32))
            journal.write_bytes(bytes(10))
            with self.assertRaises(ValueError):
                shadow.reserve(journal, bytes(32))

    def test_rename_race_and_failed_publisher(self):
        with TemporaryDirectory() as tmp:
            path, failed = Path(tmp) / "export", Path(tmp) / "failed"
            with patch.object(Path, "read_bytes", side_effect=[PermissionError(), b"{}"]):
                self.assertEqual(shadow.read_export(path, failed), {})
            with self.assertRaises(FileNotFoundError):
                shadow.read_export(path, failed, 0)
            path.write_bytes(b"{")
            with self.assertRaises(json.JSONDecodeError):
                shadow.read_export(path, failed)
            failed.touch()
            with self.assertRaises(RuntimeError):
                shadow.read_export(path, failed)
