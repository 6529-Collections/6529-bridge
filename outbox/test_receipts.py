"""Rebuild both receipt traces without needing Forge in the Python test job."""

import json
from pathlib import Path
import unittest

import rlp
from eth_hash.auto import keccak

from . import receipts as rv


def saved_trace(path, extra, schedule):
    listed = json.loads((rv.CAPTURES / path).read_bytes())
    known = {(row["blockNumber"], row["logIndex"]): row for row in listed}
    logs = []
    rest = iter(extra)
    for block, _, count in schedule:
        for index in range(count):
            event = known.get((block, index))
            logs.append(next(rest) if event is None else event)
    if list(rest):
        raise ValueError("unassigned log")
    return {"status": "Success", "logs": logs}, listed


class ReturnReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        extra = json.loads(Path(__file__).with_name("other_logs.json").read_bytes())
        gateway, cls.gateway = saved_trace("logs.json", extra["gateway"], rv.GATEWAY)
        escrow, cls.escrow = saved_trace("escrow.json", extra["escrow"], rv.ESCROW)
        cls.traces = rv.verify_capture({
            rv.TEST + ":ReturnEventsTest": {"test_results": {"testReturnLogs()": gateway}},
            rv.TEST + ":EscrowReturnEventsTest": {"test_results": {"testEscrowReturnLogs()": escrow}},
        })

    def test_receipt_positions_and_exact_listed_logs(self):
        self.assertEqual(self.traces["gateway"]["logs"], self.gateway)
        self.assertEqual(self.traces["escrow"]["logs"], self.escrow)
        self.assertEqual([e["logIndex"] for e in self.gateway], [1, 2, 0, 1])
        self.assertEqual([e["logIndex"] for e in self.escrow], [1, 2, 0, 0, 1])

    def test_execution_chain_and_trie_inputs(self):
        for name, schedule in [("gateway", rv.GATEWAY), ("escrow", rv.ESCROW)]:
            heads = self.traces[name]["headers"]
            parent = keccak(f"h{schedule[0][0] - 1}".encode("ascii"))
            for h, (number, timestamp, count) in zip(heads, schedule, strict=True):
                raw = bytes.fromhex(h["rlp"][2:])
                fields = rlp.decode(raw)
                self.assertEqual((len(fields), fields[0]), (21, parent))
                self.assertEqual(int.from_bytes(fields[8], "big"), number)
                self.assertEqual(int.from_bytes(fields[11], "big"), timestamp)
                for index, key in [(4, "transactions"), (5, "receipts")]:
                    items = [bytes.fromhex(encoded[2:]) for encoded in h[key]]
                    self.assertEqual(rv.ordered_trie(items).root_hash, fields[index])
                receipt = bytes.fromhex(h["receipts"][1][2:])
                self.assertEqual(len(rlp.decode(receipt[1:])[3]), count)
                parent = keccak(raw)
            self.assertEqual(rv.hx(parent), rv.TIPS[name])

    def test_receipt_from_different_block_does_not_open(self):
        first, other = self.traces["gateway"]["headers"][:2]
        logs = rv.parse_logs({"logs": [self.gateway[2]]})
        trie = rv.ordered_trie([bytes.fromhex(row[2:]) for row in other["receipts"]])
        nodes = [rv.hx(rlp.encode(n)) for n in trie.get_proof(rlp.encode(1))]
        self.assertEqual(list(rv.checked_logs(other, nodes, logs)), [self.gateway[2]])
        with self.assertRaisesRegex(ValueError, "MPT node hash"):
            list(rv.checked_logs(first, nodes, logs))
