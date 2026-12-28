"""Exercise the conversion independently from the optional Validator binary."""

from unittest import TestCase

from eth_hash.auto import keccak

from . import sepolia_cli as cli, sepolia_cli_storage as state, sepolia_receipts, sepolia_storage
from .receipts import _rlp


class Export(TestCase):
    def test_receipts_are_bound_to_independent_inputs(self):
        items = [cli.example(i) for i in range(len(sepolia_receipts.CALLS))]
        self.assertEqual(len(items), 16)
        self.assertEqual(sum(len(v.expected["logs"]) for v in items), 71)
        for item in items:
            p, e = item.proof, item.expected
            self.assertNotIn("checkpoint", p)
            self.assertNotIn("transactionHash", p)
            self.assertNotIn("asOfSlot", p)
            self.assertEqual(len(p["headers"]), e["headNumber"] - e["blockNumber"] + 1)
            self.assertEqual(cli.hx(keccak(bytes.fromhex(p["transaction"][2:]))), e["transactionHash"])
            self.assertEqual(cli.hx(keccak(bytes.fromhex(p["headers"][-1][2:]))), e["blockHash"])
            self.assertEqual(e["participants"], 478)

    def test_only_the_ethereum_storage_claims_are_exported(self):
        items = list(state.examples())
        self.assertEqual([len(e.proof["account"]["storageProof"]) for e in items], [10, 2, 0])
        for case in items:
            expected = case.expected
            self.assertNotIn("checkpoint", case.proof)
            self.assertEqual(expected["participants"], 461)
            self.assertEqual(expected["blockNumber"], 12396413)
            self.assertEqual(expected["codeHash"], "0x" + sepolia_storage.CODE[expected["contract"]])
            self.assertEqual(cli.hx(_rlp(bytes.fromhex(case.proof["header"][2:]))[3]), expected["stateRoot"])
            self.assertEqual("--code-only" in case.arguments("case.json"), not expected["storage"])
        data = bytes.fromhex(items[1].expected["storage"][1]["value"][2:])
        self.assertEqual(int.from_bytes(data[:16], "big", signed=True), 36)
        self.assertEqual(int.from_bytes(data[24:], "big"), 46)
        self.assertEqual(items[1].expected["timestamp"] - int.from_bytes(data[16:24], "big"), 8276)
