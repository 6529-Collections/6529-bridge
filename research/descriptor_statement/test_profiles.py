"""Small deterministic examples. No external witness or executable is needed."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from eth_abi import encode
from eth_hash.auto import keccak

from .expected import PINS, ROW, load_reference, validate
from .grant import GRANTS, group
from .offline import checker_inputs, data_gas


class ProfileTests(unittest.TestCase):
    def test_one_native_voter(self):
        # RANDAO and a vote are in the sidecar. The proposal is detached.
        head = keccak(b"6529.Pilot.IndexedLeanXmssBatch.v1") + (3).to_bytes(32, "big")
        inputs = head + bytes(range(96)) * 3
        fields = 312, 2, bytes(32), bytes([1]) * 32, bytes([2]) * 32, keccak(inputs)
        packed = encode([ROW], [fields])
        self.assertEqual(len(packed), 192)
        row = {
            "slot": 312,
            "sidecarCount": 2,
            "indexedPreimage": inputs.hex(),
            "voterIndices": [41],
            "indexed32ForFrame": fields[-1].hex(),
            "context": fields[2].hex(),
            "descriptor": fields[3].hex(),
            "detachedProposalSignatureHash": fields[4].hex(),
            "frameBytes": packed.hex(),
        }
        self.assertEqual(validate(row), fields)
        for change in (
            {"sidecarCount": 3},
            {"slot": 313},
            {"indexedPreimage": inputs[:-1].hex()},
            {"voterIndices": []},
            {"voterIndices": [41, 42]},
            {"indexed32ForFrame": fields[3].hex()},
            {"detachedProposalSignatureHash": fields[2].hex()},
            {"frameBytes": packed[:-1].hex()},
        ):
            with self.subTest(fields=tuple(change)), self.assertRaises(ValueError):
                validate({**row, **change})

    def test_order_and_native_messages(self):
        inputs = (13, [1, 2], *(bytes([k]) * 32 for k in (1, 2, 3)))
        ref = group(*inputs)
        for i, replacement in enumerate((14, [2, 1], bytes(32), bytes(32), bytes(32))):
            other = list(inputs)
            other[i] = replacement
            self.assertNotEqual(group(*other), ref)

    def test_profile_selects_fixed_verifier(self):
        for n in PINS:
            indexed = checker_inputs({"seats": n, "mode": "indexed"})
            fast = checker_inputs({"seats": n, "mode": "fast"})
            grant = checker_inputs(
                {"seats": n, "mode": "grant", "grantSha256": GRANTS[n]}
            )
            self.assertEqual(indexed, fast)
            self.assertNotEqual(grant[-1], indexed[-1])
            self.assertNotEqual(grant[-2], indexed[-2])
            if n == 4096:
                self.assertEqual(grant[1][0], 5)
                self.assertEqual(indexed[1][0], 3)
            for kind, digest in (
                ("grant", None),
                ("grant", "00" * 32),
                ("fast", GRANTS[n]),
            ):
                with self.assertRaises(ValueError):
                    checker_inputs({"seats": n, "mode": kind, "grantSha256": digest})

    def test_reference_pin_precedes_decode(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "bad.dat"
            file.write_bytes(b"untrusted")
            for n in PINS:
                with self.assertRaisesRegex(ValueError, "different guest expectation"):
                    load_reference(n, file)

    def test_data_floor_is_a_lower_bound_only(self):
        self.assertEqual(data_gas(b""), 0)
        self.assertEqual(data_gas(bytes(5)), 50)
        self.assertEqual(data_gas(bytes([0, 1, 255])), 90)
        self.assertEqual(data_gas(bytes([1]) * 100), 4000)
