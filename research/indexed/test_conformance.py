"""Test the negative controls against the packet inventory and recorded ABI."""
import json
import unittest
from collections import Counter

from eth_abi import decode, encode

from . import conformance as c
from .compile_lab import HERE
from .read_paths import preview_args
from .state_machine import Step


class FormatTests(unittest.TestCase):
    def steps(self):
        for profile in ("choice", "cached"):
            route = json.loads((HERE / (profile + ".json")).read_bytes())["tests"]["two"]
            for row in route["steps"]:
                yield Step.load(row, route["latest"])

    def test_fixed_sections_and_error_counts(self):
        for step in self.steps():
            args = preview_args(step)
            cases = list(c.preview_cases(args))
            self.assertEqual(len({packet for _, packet, _, _ in cases}), 39)
            self.assertEqual(Counter(module for _, _, module, _ in cases),
                             {"Burst": 5, c.KECCAK: 32, c.AIR: 2})
            original = decode(c.TYPES, args)
            for label, packet, module, reason in cases:
                changed = decode(c.TYPES, packet)
                self.assertEqual(sum(a != b for a, b in zip(original, changed, strict=True)), 1, label)
                self.assertEqual(encode(c.TYPES, changed), packet)
                if module == c.KECCAK:
                    self.assertEqual(changed[-1][:32], original[-1][:32])
                    self.assertEqual(changed[-1][14048:], original[-1][14048:])
                    self.assertEqual(reason, "InvalidProof" if label.startswith("omission")
                                     else "InvalidFieldElement")

    def test_preparation_vectors_retain_distinct_abi_calls(self):
        for step in self.steps():
            initial = step.height == 296
            types, generate = ((c.PREPARE, c.enrollment_cases) if initial else
                               (c.ADVANCE, c.continuation_cases))
            packet = step.first[4:]
            row = decode(types, packet)
            self.assertEqual(encode(types, row), packet)
            encoded = {encode(types, changed) for _, changed, _, _ in generate(row)}
            self.assertNotIn(packet, encoded)
            self.assertEqual(len(encoded), 12 if initial else 11)

    def test_matching_error_from_wrong_contract_is_insufficient(self):
        addresses = {"Burst": "gate", c.KECCAK: "core", "Initial": "first"}
        error = "0x" + c.selector("InvalidProof()").hex()
        leaf = dict(to="core", type="STATICCALL", error="reverted", output=error)
        tree = dict(leaf, to="gate", type="CALL", calls=[{"to": "ok"}, leaf])
        c.check_origin(tree, addresses, c.KECCAK, "InvalidProof")
        recorded = dict(leaf, to="first", type="CALL")
        c.check_origin(dict(tree, calls=[recorded]), addresses, "Initial", "InvalidProof")
        for bad in ([], [recorded], [leaf, leaf], [dict(leaf, output="0x")],
                    [dict(leaf, to="first")], [dict(leaf, type="CALL")]):
            with self.subTest(children=bad), self.assertRaises(ValueError):
                c.check_origin(dict(tree, calls=bad), addresses, c.KECCAK, "InvalidProof")

    def test_decoder_requires_local_explicit_revert(self):
        def reject(reason, cause):
            def rpc(method, *args):
                if method == "eth_call":
                    raise ValueError(reason)
                return {"failed": True, "returnValue": "0x", "structLogs": [cause]}
            return rpc
        refusal = dict(code=3, data="0x")
        local = dict(depth=1, op="REVERT")
        c.empty_revert(reject(refusal, local), "core", "client", b"")
        for reason, cause in ((dict(code=-1, data="0x"), local), (dict(code=3, data="0x01"), local),
                              (refusal, dict(local, depth=2)), (refusal, dict(local, op="INVALID"))):
            with self.subTest(error=reason, step=cause), self.assertRaises(ValueError):
                c.empty_revert(reject(reason, cause), "core", "client", b"")
