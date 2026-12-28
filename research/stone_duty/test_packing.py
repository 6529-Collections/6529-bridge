"""Offline checks for the public proof encoding, independent of the large archives."""

import unittest

from .packing import compress, evidence, expand

HEADER = bytes.fromhex("0001020304050607")
LONG = bytes(range(32))
SHORT = bytes(range(20)) + bytes(12)
PAD = bytes(24)


class PackingTests(unittest.TestCase):
    def test_bit_positions_and_payload_order(self):
        raw = HEADER + LONG + SHORT + LONG + bytes(32) + PAD
        packed = (
            HEADER + (10).to_bytes(32, "big") + LONG + SHORT[:20] + LONG + bytes(20)
        )
        self.assertEqual(compress(raw), packed)
        self.assertEqual(expand(packed, 5), raw)

    def test_multiple_masks_and_last_bit(self):
        raw = HEADER + LONG * 255 + SHORT + SHORT + LONG + SHORT + PAD
        masks = (1 << 255).to_bytes(32, "big") + (5).to_bytes(32, "big")
        packed = HEADER + masks + LONG * 255 + SHORT[:20] * 2 + LONG + SHORT[:20]
        self.assertEqual(compress(raw), packed)
        self.assertEqual(expand(packed, 260), raw)

    def test_limits(self):
        for words in (2, 3, 256, 257, 258, 8191, 8192):
            for w in (LONG, SHORT):
                with self.subTest(words=words, width=32 if w == LONG else 20):
                    raw = HEADER + w * (words - 1) + PAD
                    self.assertEqual(expand(compress(raw), words), raw)
        for raw in (
            b"",
            HEADER + PAD,
            HEADER + SHORT + PAD + b"x",
            HEADER + LONG * 8192 + PAD,
        ):
            with self.assertRaises(ValueError):
                compress(raw)

    def test_padding_and_explicit_width_are_mandatory(self):
        with self.assertRaisesRegex(ValueError, "framing"):
            compress(HEADER + LONG + bytes(23) + b"x")
        canonical = compress(HEADER + SHORT + PAD)
        for count in (1, 3, 8193):
            with self.assertRaises(ValueError):
                expand(canonical, count)
        invalid = [
            canonical[:-1],
            canonical + b"x",
            canonical[:39],
            HEADER + bytes(32) + SHORT,
            HEADER + (3).to_bytes(32, "big") + SHORT[:20],
        ]
        for packed in invalid:
            with self.assertRaises(ValueError):
                expand(packed, 2)

    def test_wrapper_includes_proof_parameters_and_both_public_values(self):
        raw = HEADER + SHORT + LONG + PAD
        wire = {
            "proof": raw.hex(),
            "proofWords": 3,
            "params": [11, 21],
            "p": [31, 41],
            "z": 51,
            "alpha": 61,
        }
        values = b"".join(n.to_bytes(32, "big") for n in (11, 21, 31, 41, 51, 61))
        self.assertEqual(evidence(wire), bytes([2]) + values + compress(raw))
        with self.assertRaises(ValueError):
            evidence(dict(wire, proofWords=4))


if __name__ == "__main__":
    unittest.main()
