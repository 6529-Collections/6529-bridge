"""Conformance of the offline Rule 19 NETWORK state example."""

from hashlib import sha256
from unittest import TestCase

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h, number
from reader.codec import blob, parse
from .network_decision import BLOCK, NETWORK_FILE, OUTPUT, TYPES, app_record, fixture


class NetworkDecisionTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = parse(NETWORK_FILE.read_bytes())
        cls.frames = {r["slot"]: r for r in cls.source["blocks"]}
        cls.body = fixture()
        (cls.root, cls.proposal, cls.entry, *cls.proofs, cls.header, state) = decode(TYPES, cls.body)
        cls.words = [state[i:i+32] for i in range(0, 576, 32)]
        cls.fields = cls.proofs[0][6:38]
        cls.keys = (b"\x01\x0b" + cls.proposal, b"\x01\x3d" + cls.proposal,
                    bytes.fromhex("0f010000000000000000"), bytes.fromhex("0e060002"))

    def test_reproduce_exact_fixture(self):
        self.assertEqual(self.body, OUTPUT.read_bytes())
        self.assertEqual(sha256(self.body).hexdigest(),
                         "106d7bcfcc66d727d11952b7bd03a4d8fc9f04626ba844d4ffc29b88991dc1a3")

    def test_separate_synthetic_checkpoint(self):
        self.assertEqual(self.root, BLOCK)
        self.assertEqual(self.header, blob(self.frames[442]["header"], 468))
        self.assertEqual(self.header[216:248], keccak(b"".join(self.words)))
        self.assertEqual(h("BlockRoot.v1", 1, self.header[216:248], self.fields), BLOCK)
        self.assertEqual(tuple(map(number, self.words[2:6])), (19, 18, 1796032800000, 221))
        self.assertNotEqual(blob(self.frames[449]["finalizedRoot"]), BLOCK)
        self.assertEqual(blob(self.frames[450]["finalizedRoot"]), BLOCK)

    def test_executed_means_a_pending_native_call(self):
        proposal, votes, pending, register = [
            app_record(p, k, v, self.fields, self.words)
            for p, k, v in zip(self.proofs, self.keys, (2, 1, 1, 1), strict=True)
        ]
        self.assertEqual(len(proposal), 437)
        self.assertEqual(proposal[68:76], bytes.fromhex("000000130d030001"))
        self.assertEqual(proposal[394], 2)
        self.assertEqual(number(proposal[401:417]), 540_000)
        self.assertEqual(number(proposal[425:433]), 540_000)
        self.assertEqual(votes, bytes.fromhex("013d0001000000013f"))
        self.assertEqual(pending[-106:-74], self.proposal)
        self.assertEqual(pending[-42:-10], self.entry)
        self.assertEqual(register[4:24], bytes([2])*20)
        self.assertEqual(register[59], 2)

    def test_key_version_and_state_are_bound(self):
        other = blob(self.frames[440]["state"], 576)
        wrong_words = [other[i:i+32] for i in range(0, 576, 32)]
        for i, proof in enumerate(self.proofs):
            with self.subTest(index=i):
                version = 2 if i == 0 else 1
                with self.assertRaisesRegex(ValueError, "member key"):
                    app_record(proof, self.keys[i-1], version, self.fields, self.words)
                with self.assertRaisesRegex(ValueError, "record schema"):
                    app_record(proof, self.keys[i], 3-version, self.fields, self.words)
                with self.assertRaisesRegex(ValueError, "state proof header"):
                    app_record(proof, self.keys[i], version, self.fields, wrong_words)
                with self.assertRaisesRegex(ValueError, "membership encoding"):
                    app_record(proof[:-1], self.keys[i], version, self.fields, self.words)
                with self.assertRaisesRegex(ValueError, "membership path"):
                    app_record(proof[:-1] + bytes([proof[-1] ^ 1]), self.keys[i], version, self.fields, self.words)
