"""Fast public-fixture checks, independent of Cargo, private archives and the local EVM."""

from unittest import TestCase

from eth_abi import encode
from eth_hash.auto import keccak

from research.link_packing.packet import pack
from research.link_packing.test_packet import sample as decoded
from research.quorum_prover.fixture import registered, sample
from research.quorum_prover.rotation import windows

from .prover import WORDS
from .report import ARGS, DELIVER, application, arithmetic


class InputTests(TestCase):
    def test_openings(self):
        words = registered()
        self.assertEqual(WORDS, words)
        arithmetic(words, 6)
        self.assertEqual([89000, 87500, 106500], words[-3:])

    def test_order_of_count(self):
        rows = windows()
        a, b, c, d = (rows[h] for h in (552, 576, 584, 592))
        for i, w in enumerate((a, b, c, d)):
            arithmetic(w, 6 if i < 2 else 5)
        self.assertEqual(a[:12], b[:12])
        self.assertEqual(a[13:16], b[13:16])
        self.assertEqual((0, 90000, 8, 106500), (a[12], a[16], b[12], b[16]))
        self.assertEqual(c[:9], d[:9])
        self.assertEqual((20500, 0, 90000), (c[0], c[5], c[6]))
        self.assertEqual(71500, d[15])

    def test_strict(self):
        for k in range(3):
            masks = [31, 31, 31, 32]
            masks[k] = 15
            with self.subTest(k=k), self.assertRaisesRegex(ValueError, "insufficient"):
                arithmetic(sample([2] * 6, *masks), 6)

    def test_order_and_membership(self):
        for bad in (
            WORDS[:15] + [WORDS[16]] * 2,
            sample([2] * 6, 63, 31, 31, 1),
            sample([2] * 6, 63, 31, 63, 2),
            WORDS[:-1],
            [2**32] + WORDS[1:],
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                arithmetic(bad, 6)
        words = windows()[584]
        for k in range(9, 13):
            bad = words.copy()
            bad[k] |= 32
            with self.subTest(k=k), self.assertRaisesRegex(ValueError, "mask"):
                arithmetic(bad, 5)

    def test_wire(self):
        evidence, nic = decoded()
        packet = pack(evidence, nic)
        # Arbitrary bytes to exercise framing only. The proof identity is checked separately.
        witness = b"x" * 65512
        for packed, proof, expected in (
            (False, b"", 79396),
            (True, b"", 59396),
            (True, witness, 124932),
        ):
            data = DELIVER + encode(
                ARGS, [packet if packed else evidence, proof if packed else nic, 36, 1]
            )
            self.assertEqual(len(data), expected)
            self.assertEqual(
                application(data, packed, bool(proof)), (evidence, nic, proof)
            )
            with self.assertRaises(ValueError):
                application(data + bytes(32), packed, bool(proof))
            with self.assertRaises(ValueError):
                application(data, packed, not proof)
            if not proof and packed:
                self.assertEqual(
                    keccak(data).hex(),
                    "73258767f385045281537fb0255b0049642651c66dea2a7cd0ef1285fbcf061a",
                )
