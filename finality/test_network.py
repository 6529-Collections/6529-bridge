"""Conformance checks on the checked NETWORK history and its signed inputs."""

from copy import deepcopy
import json
import unittest

from .codec import ZERO, hx, raw
from .eth_input import eth_head
from .network import proposals
from .replay import NETWORK_FILE, replay


class NetworkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = json.loads(NETWORK_FILE.read_text())

    def test_only_the_finalized_call_root_qualifies(self):
        rows = self.source["blocks"]
        answers = replay(self.source, checked_network=True)
        self.assertEqual(answers[17][1], 16)
        self.assertEqual(answers[18], (26, 18, rows[10]["root"]))
        self.assertEqual(answers[-1], (58, 50, rows[42]["root"]))
        self.assertEqual(sum(r["txCount"] for r in rows), 9)
        with self.assertRaisesRegex(ValueError, "schedule"):
            replay(self.source, checked=True)

    def test_reject_wrong_attestation_signature(self):
        rows = self.source["blocks"]
        # A valid signature from a different domain cannot attest the head.
        item = rows[4]["system"][0][:-192] + rows[4]["header"][-192:]
        with self.assertRaisesRegex(ValueError, "BLS signature"):
            eth_head(item, self.source["rosters"][0])

    def test_reject_approval_by_different_member(self):
        rows = {b["slot"]: b for b in deepcopy(self.source["blocks"])}
        tx = rows[441]["txs"][0]
        encoded = bytearray(raw(tx["encoded"], None))
        # Replace only the first direct proof with the next wallet's proof.
        offset = 181 + 36 + 45
        encoded[offset:offset+65] = encoded[offset+114:offset+179]
        tx["encoded"] = hx(encoded)
        with self.assertRaisesRegex(ValueError, "direct approval signer"):
            proposals(rows, self.source["rosters"][0])

    def test_reject_missing_head_or_changed_call(self):
        data = deepcopy(self.source)
        data["blocks"][4]["system"].clear()
        with self.assertRaisesRegex(ValueError, "system items"):
            replay(data, checked_network=True)
        data = deepcopy(self.source)
        data["entries"][0]["origin"] = hx(ZERO)
        with self.assertRaisesRegex(ValueError, "NETWORK outbox"):
            replay(data, checked_network=True)
