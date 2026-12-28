"""Deterministic offline checks. Only the repository ABI fixtures are needed."""

import unittest
from hashlib import sha256

from eth_abi import encode
from eth_hash.auto import keccak

from tools.r19.sepolia import raw

from .offline import statement
from .statement import (
    ALTERED,
    EXPECTED,
    METADATA_SHA,
    PROFILE_SHA,
    SIG_SHA,
    digest,
    packet_02b,
    sidecar_hash,
)


class TestSmallDescriptor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, link = packet_02b()
        cls.frames = link[-1]

    def test_exact_role_order_and_carried_duty(self):
        signatures = []
        for slot, frame in enumerate(self.frames, 312):
            self.assertEqual(frame[0][2], slot)
            for sig in frame[3:5]:
                self.assertEqual(int.from_bytes(sig[:4], "big"), slot - 288)
                signatures.append(sig)
            if frame[6]:
                self.assertEqual(int.from_bytes(frame[6][:4], "big"), slot - 289)
                signatures.append(frame[6])
        self.assertFalse(self.frames[0][6])
        self.assertTrue(self.frames[-1][6])
        self.assertEqual(len(signatures), 24)
        self.assertEqual(sha256(b"".join(signatures)).hexdigest(), SIG_SHA)

    def test_sidecar_uses_indexed_order_and_exact_bytes(self):
        bind = bytes(32)
        reveal, vote = self.frames[-1][4], self.frames[-1][6]

        def tagged(name, *values):
            return keccak(
                encode(
                    ["bytes32", *[t for t, _ in values]],
                    [keccak(("6529." + name).encode()), *[v for _, v in values]],
                )
            )

        for values in ([reveal], [reveal, vote]):
            n = len(values)
            nodes = [
                tagged(
                    "NativeShsSignature.v1", ("uint32", index), ("bytes32", keccak(sig))
                )
                for index, sig in enumerate(values)
            ]
            top = (
                nodes[0]
                if n == 1
                else tagged(
                    "MerkleNode.v1", ("bytes32", nodes[0]), ("bytes32", nodes[1])
                )
            )
            tree = tagged("NativeShsSignatures.v1", ("uint32", n), ("bytes32", top))
            expected = tagged(
                "NativeShsSidecar.v1",
                ("uint8", 1),
                ("bytes32", bind),
                ("uint32", n),
                ("uint32", n * 2264),
                ("bytes32", tree),
            )
            self.assertEqual(sidecar_hash(bind, values), expected)
        self.assertNotEqual(
            sidecar_hash(bind, [reveal, vote]), sidecar_hash(bind, [vote, reveal])
        )
        altered = vote[:-1] + bytes([vote[-1] ^ 1])
        self.assertNotEqual(
            sidecar_hash(bind, [reveal, vote]), sidecar_hash(bind, [reveal, altered])
        )
        for bad in ([], [reveal, vote, vote], [vote[:-1]]):
            with self.assertRaisesRegex(ValueError, "sidecar width"):
                sidecar_hash(bind, bad)

    def test_public_input_matches_static_abi(self):
        rows = [
            (i, 1, bytes(32), bytes(32), keccak(f[3]), bytes(32))
            for i, f in enumerate(self.frames, 312)
        ]
        shape = "(uint64,uint32,bytes32,bytes32,bytes32,bytes32)"
        expected = keccak(
            encode(
                ["bytes32", "uint256", shape + "[9]"],
                [keccak(b"6529.Pilot.DescriptorFrames.v1"), 9, rows],
            )
        )
        records = [encode([shape], [r]) for r in rows]
        self.assertEqual(digest(records), expected)
        self.assertNotEqual(digest(records[::-1]), expected)
        for bad in (records[1:], [records[0][:-1], *records[1:]]):
            with self.assertRaisesRegex(ValueError, "nine frame"):
                digest(bad)

    def test_report_boundary(self):
        report = {
            "public32": EXPECTED,
            "altered": ALTERED,
            "metadataSha256": METADATA_SHA,
            "profileSha256": PROFILE_SHA,
            "proofVerifiedOnChain": False,
            "projection": EXPECTED + "00" * 224,
        }
        claim, other = statement(report)
        self.assertEqual(bytes.fromhex(claim), raw(EXPECTED))
        self.assertEqual(bytes.fromhex(other), raw(ALTERED))
        for field, value in (
            ("public32", ALTERED),
            ("altered", EXPECTED),
            ("projection", ALTERED),
            ("proofVerifiedOnChain", True),
            ("metadataSha256", SIG_SHA),
        ):
            with self.assertRaises(ValueError):
                statement(report | {field: value})
