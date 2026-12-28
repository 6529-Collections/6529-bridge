"""Exercise mirror selection and observation policy with scripted RPC responses."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from eth_abi import decode, encode

from .archive import MAX_PROOF, filename, lookup
from .read_paths import OPEN, openings
from .replay import selector
from .state_machine import word


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.root = word(304)
        self.item, self.absent, _ = openings(304)
        self.gate = "0x" + "11" * 20
        self.a, self.b = [Path(self.enterContext(TemporaryDirectory())) for _ in range(2)]
        self.head = {"number": "0x17", "hash": "0x" + "aa" * 32}
        self.last = dict(self.head)
        self.current = self.root
        self.timestamp = 3000
        self.calls = []
        self.replies = []
        self.snapshots = [self.head, self.last]

    def rpc(self, method, *args):
        if method == "eth_chainId":
            return "0x7a69"
        if method == "eth_getBlockByNumber":
            self.assertEqual(args, ("latest", False))
            return self.snapshots.pop(0)
        self.assertEqual(method, "eth_call")
        tx, tag = args
        self.assertEqual(tag, self.head["number"])
        self.assertEqual(tx["to"], self.gate)
        data = bytes.fromhex(tx["data"][2:])
        if data == selector("published(bytes32)") + self.root:
            return "0x" + word(self.timestamp).hex()
        if data == selector("latest()"):
            return "0x" + (word(1) + self.current + bytes(320)).hex()
        self.assertEqual(data[:4], selector(OPEN))
        self.calls.append(decode(["bytes32", "bytes", "bytes", "uint64", "bool"], data[4:]))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return "0x" + reply.hex()

    def fetch(self, **policy):
        return lookup(self.rpc, self.gate, self.root, self.item.key, [self.a, self.b], **policy)

    def test_full_request_pinned_across_mirrors(self):
        name = filename(self.root, self.item.key)
        self.assertNotEqual(name, filename(word(296), self.item.key))
        self.assertNotEqual(name, filename(self.root, self.absent.key))
        (self.a / name).write_bytes(self.absent.proof)
        (self.b / name).write_bytes(self.item.proof)
        self.replies = [ValueError({"code": 3, "data": "0x" + selector("WrongKey()").hex()}),
                        encode(["bytes"], [self.item.value])]
        result = self.fetch(oldest_ms=self.timestamp)
        self.assertEqual((result.status, result.provider, result.value), ("present", 1, self.item.value))
        self.assertEqual((result.block_number, result.block_hash), (23, self.head["hash"]))
        self.assertEqual(result.failures, ("WrongKey",))
        self.assertEqual(self.calls, [(self.root, self.item.key, p, self.timestamp, True)
                                      for p in (self.absent.proof, self.item.proof)])

    def test_no_response_cannot_prove_absence(self):
        (self.b / filename(self.root, self.item.key)).write_bytes(bytes(MAX_PROOF + 1))
        result = self.fetch()
        self.assertEqual(result.status, "no-proof")
        self.assertEqual(result.failures, ("unavailable", "size"))
        self.assertEqual((result.provider, result.value, result.proof), (None, None, None))
        self.assertEqual(self.calls, [])

    def test_authenticated_absence_returns_empty_bytes(self):
        (self.b / filename(self.root, self.absent.key)).write_bytes(self.absent.proof)
        self.replies = [encode(["bytes"], [b""])]
        result = lookup(self.rpc, self.gate, self.root, self.absent.key, [self.a, self.b], latest=False)
        self.assertEqual((result.status, result.value, result.provider), ("absent", b"", 1))
        self.assertEqual(self.calls, [(self.root, self.absent.key, self.absent.proof, 0, False)])

    def test_policy_refusals_avoid_archive_lookup(self):
        for timestamp, head, expected in ((0, self.root, "unpublished"), (2999, self.root, "too-old"),
                                           (3000, word(312), "superseded")):
            self.snapshots = [self.head, self.last]
            self.timestamp, self.current = timestamp, head
            result = self.fetch(oldest_ms=3000)
            self.assertEqual((result.status, result.failures, result.value), (expected, (), None))
        self.assertEqual(self.calls, [])

    def test_unknown_rpc_failure_does_not_switch_providers(self):
        for store in (self.a, self.b):
            (store / filename(self.root, self.item.key)).write_bytes(self.item.proof)
        self.replies = [ValueError({"code": -32000, "message": "RPC failure"})]
        with self.assertRaisesRegex(ValueError, "RPC failure"):
            self.fetch()
        self.assertEqual(len(self.calls), 1)

    def test_replaced_block_discards_successful_opening(self):
        self.last["hash"] = "0x" + "bb" * 32
        (self.a / filename(self.root, self.item.key)).write_bytes(self.item.proof)
        self.replies = [encode(["bytes"], [self.item.value])]
        with self.assertRaisesRegex(ValueError, "head changed"):
            self.fetch()

    def test_malformed_reply_cannot_prove_absence(self):
        (self.a / filename(self.root, self.item.key)).write_bytes(self.item.proof)
        self.replies = [encode(["bytes"], [b""]) + word(0)]
        with self.assertRaisesRegex(ValueError, "invalid opening response"):
            self.fetch()
