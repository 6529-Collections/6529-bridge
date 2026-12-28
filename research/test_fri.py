"""The fixtures are public. All mutations stay in memory."""

from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from . import fri
from .trace import P, REPLAY, TIP, h, public_trace


def flipped(raw, offset):
    changed = bytearray(raw)
    changed[offset] ^= 1
    return bytes(changed)


def wire(obj):
    return json.dumps(obj, separators=(",", ":")).encode()


class FriTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = REPLAY.read_bytes()
        cls.replay = json.loads(cls.data)
        cls.proof = fri.prove(cls.data)

    def test_fixture(self):
        trace, _ = public_trace(self.data)
        self.assertEqual(trace[15::16], (749,) * 7 + (1200,))
        self.assertEqual(trace[112], 150)
        self.assertEqual(self.replay['epochs'][-1]['tip'], "0x" + TIP.hex())
        self.assertTrue(fri.verify(self.data, self.proof))
        self.assertEqual(h(self.proof).hex(),
                         "f9eab4662da79e79f2c53fa9b5c4187ae5c38c4c791d3019bf600846cd96730f")
        self.assertEqual(self.proof, Path(__file__).with_name("weights.fri").read_bytes())
        self.assertEqual(self.proof, fri.prove(wire(self.replay)))

    def test_domain_and_interpolation(self):
        self.assertEqual(pow(fri.OMEGA, fri.N // 2, P), P - 1)
        # Independent Horner evaluation of a full-degree (127) polynomial.
        coefficients = [i * i + 1 for i in range(fri.K)]

        def evaluate(i):
            x, y = pow(fri.OMEGA, i, P), 0
            for c in reversed(coefficients):
                y = (y * x + c) % P
            return y

        trace = [evaluate(i) for i in range(0, fri.N, fri.RATE)]
        self.assertEqual(fri.extend(trace), [evaluate(i) for i in range(fri.N)])

    def test_bad_shape_and_noncanonical_fields(self):
        end = 40 + 32 * fri.ROUNDS
        for position in [end, end + 8, end + 16]:
            bad = self.proof[:position] + P.to_bytes(8, 'big') + self.proof[position+8:]
            with self.assertRaisesRegex(ValueError, "noncanonical field"):
                fri.verify(self.data, bad)
        for bad in [b'', self.proof[:-1], self.proof + b'\0', bytes(65537), self.proof[:300]]:
            with self.assertRaises(ValueError):
                fri.verify(self.data, bad)

    def test_boundaries_and_all_roots(self):
        for i in [0, 8, *range(40, 40 + fri.ROUNDS * 32, 32), 270, 277, 540, 1800, 4100, -1]:
            with self.subTest(offset=i), self.assertRaises(ValueError):
                fri.verify(self.data, flipped(self.proof, i))

    def test_public_commitments_and_roster(self):
        for key in ['target', 'tip', 'certificate']:
            doc = deepcopy(self.replay)
            original = doc['epochs'][-1][key]
            doc['epochs'][-1][key] = "0x" + flipped(bytes.fromhex(original[2:]), 8).hex()
            with self.subTest(key=key), self.assertRaises(ValueError):
                fri.verify(wire(doc), self.proof)
        for key, value in [('weight', 101), ('active', True), ('publicKey', '0x' + '01' * 32)]:
            doc = deepcopy(self.replay)
            doc['epochs'][-1]['roster'][2][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                fri.verify(wire(doc), self.proof)

    def test_malformed_public_data(self):
        for bad in [b'[]', b'{"x":1,"x":2}', self.data[:-10]]:
            with self.assertRaises(ValueError):
                fri.verify(bad, self.proof)
        for key, val in [('totalWeight', P), ('signedWeight', True),
                         ('roster', []), ('epoch', -1)]:
            doc = deepcopy(self.replay)
            doc["epochs"][0][key] = val
            with self.subTest(key=key), self.assertRaises(ValueError):
                fri.verify(wire(doc), self.proof)
        doc = deepcopy(self.replay)
        epoch = doc["epochs"][0]
        raw = bytearray.fromhex(epoch['certificate'][2:])
        raw[198:200] = raw[8056:8058]
        epoch["certificate"] = "0x" + raw.hex()
        with self.assertRaisesRegex(ValueError, "signer order"):
            fri.verify(wire(doc), self.proof)

    def test_signature_blindness_is_explicit(self):
        # This changes the certificate digest and challenges. A fresh proof
        # still passes because this experiment cannot authenticate voters.
        doc = deepcopy(self.replay)
        epoch = doc['epochs'][0]
        raw = bytes.fromhex(epoch['certificate'][2:])
        epoch['certificate'] = '0x' + flipped(raw, -1).hex()
        other = wire(doc)
        with self.assertRaisesRegex(ValueError, "wrong statement"):
            fri.verify(other, self.proof)
        self.assertTrue(fri.verify(other, fri.prove(other)))

    def test_underweight_column_has_no_authority(self):
        # One seat listed at the final epoch makes a valid interpolation input.
        # The result must never be used as evidence of a quorum.
        doc = deepcopy(self.replay)
        epoch = doc['epochs'][-1]
        raw = bytes.fromhex(epoch['certificate'][2:])
        epoch['certificate'] = '0x' + (raw[:196] + bytes([0, 1]) + raw[198:8056]).hex()
        epoch['signedWeight'] = 150
        other = wire(doc)
        self.assertEqual(public_trace(other)[0][-16:], (150,) * 16)
        with self.assertRaisesRegex(ValueError, "wrong statement"):
            fri.verify(other, self.proof)
        self.assertTrue(fri.verify(other, fri.prove(other)))

    def test_alternative_low_degree_column_fails_public_check(self):
        trace, public = public_trace(self.data)
        # Build internally consistent trees and folds for a different witness
        # under the original public transcript. Only the prover is modified.
        with patch.object(fri, "public_trace", return_value=((0,) + trace[1:], public)):
            false = fri.prove(self.data)
        with self.assertRaisesRegex(ValueError, "public weight trace"):
            fri.verify(self.data, false)

    def test_high_degree_with_correct_public_samples(self):
        trace, _ = public_trace(self.data)
        true = fri.extend(trace)
        # Add X^128 - 1, vanishing on all public samples. The resulting
        # degree-128 polynomial folds to a nonconstant final layer.
        false = [(v + pow(fri.OMEGA, i * fri.K, P) - 1) % P for i, v in enumerate(true)]
        self.assertEqual(tuple(false[::fri.RATE]), trace)
        self.assertNotEqual(false, true)
        with patch.object(fri, 'extend', return_value=false):
            with self.assertRaisesRegex(ValueError, "not constant"):
                fri.prove(self.data)
            # A cheating prover overwrites the last fold with a constant.
            # Merkle paths authenticate, so the fold equation must catch it.
            fold = fri.fold
            calls = 0

            def cheat(a, b, x, beta):
                nonlocal calls
                calls += 1
                if calls > fri.N - 2 * fri.RATE:
                    return 0
                return fold(a, b, x, beta)

            with patch.object(fri, "fold", cheat):
                forged = fri.prove(self.data)
        with self.assertRaisesRegex(ValueError, "fold mismatch"):
            fri.verify(self.data, forged)

    def test_queries_are_distinct_and_outside_trace(self):
        state = h(fri.CONFIG + self.proof[8:40])
        for r in range(fri.ROUNDS):
            pos = 40 + 32 * r
            state, _ = fri.challenge(state, r, self.proof[pos:pos + 32])
        end = 40 + 32 * fri.ROUNDS
        queries = fri.queries(state, int.from_bytes(self.proof[end:end + 8], "big"))
        self.assertEqual(len(set(queries)), fri.QUERIES)
        self.assertTrue(all(0 <= i < fri.N // 2 and i % fri.RATE for i in queries))


if __name__ == "__main__":
    unittest.main()
