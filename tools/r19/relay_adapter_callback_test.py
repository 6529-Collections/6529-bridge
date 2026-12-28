"""Drive the single-use callback through real pipes on separate local chains.

These tests require the isolated Foundry build described in operator-wire.md.
The caller here is a test harness. Actual spending policy belongs to the operator.
"""

import subprocess
import sys
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from eth_abi import decode

from reader.codec import parse

from . import relay_adapter as wire
from . import relay_adapter_callback as callback
from .sepolia import ROOT


def _record():
    # The first dynamic field of the application fixture is the exact public
    # record observed at the local validator, independent of the relay proof.
    data = (ROOT / "fixtures/r19/state/proofnic.abi").read_bytes()
    return decode(["bytes"], data)[0]


@contextmanager
def _child(mode, *, rejected=False, stock=False):
    module = "tools.r19.clock_operator" if stock else "tools.r19.relay_adapter_callback"
    command = [sys.executable, "-B", "-m", module, mode]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:

        def exchange(message):
            callback._write(child.stdin, message)
            return parse(child.stdout.readline(callback.MAX_LINE + 1))

        try:
            yield exchange
        finally:
            child.stdin.close()
        if child.wait(timeout=15) != int(rejected) or child.stdout.read():
            raise AssertionError("unexpected callback exit or additional response")


class CallbackTests(TestCase):
    @classmethod
    def setUpClass(cls):
        raw = _record()
        cls.request = {"op": "quote", "record": wire.hx(raw)}
        cls.record_digest = sha256(raw).hexdigest()

    def test_frame_boundaries(self):
        for data in (
            b'{"op":"quote","record":"0x"}',
            b'{"op":"quote","record":"0x","record":"0x"}\n',
            b'{"op":"quote","record":"0x","extra":false}\n',
            b'{"op":"submit","record":"0x"}\n',
            b" " * callback.MAX_LINE + b"\n",
        ):
            with self.assertRaises(ValueError):
                callback._read(BytesIO(data), "quote", "record")
        with self.assertRaises(EOFError):
            callback._read(BytesIO(), "quote", "record")

    def test_wrong_record(self):
        wrong = wire.hx(bytes(1092))
        with _child("direct", rejected=True) as exchange:
            self.assertEqual(exchange({"op": "quote", "record": wrong}), {"error": "rejected"})

    def test_wrong_verifier_build(self):
        changed = {"bytecode": {"object": "0x000102"}}
        with patch.object(callback, "artifact", return_value=changed), self.assertRaises(ValueError):
            callback._build("CompactLink")

    def test_preview_without_submit(self):
        with _child("direct") as exchange:
            wire.validate(exchange(self.request))

    def test_wrong_recheck(self):
        with _child("direct", rejected=True) as exchange:
            wire.validate(exchange(self.request))
            result = exchange({"op": "recheck", "calldata_hash": "0x" + "ff" * 32})
            self.assertEqual(result, {"error": "rejected"})

    def _pair(self, exchange):
        self.assertEqual(self.record_digest, callback.RECORD_SHA)
        q = exchange(self.request)
        fresh = exchange({"op": "recheck", "calldata_hash": q["calldata_hash"]})
        wire.recheck(q, fresh, at=fresh["quoted_at"])
        self.assertLess(q["observed_block"], fresh["observed_block"])
        self.assertEqual(q["valid_until"], fresh["valid_until"])
        return q, fresh

    def test_approval_for_original_observation(self):
        with _child("direct", rejected=True) as exchange:
            q, _ = self._pair(exchange)
            self.assertEqual(exchange({"op": "submit", "quote": q}), {"error": "rejected"})

    def test_changed_cost(self):
        with _child("direct", rejected=True) as exchange:
            _, q = self._pair(exchange)
            q["operating_cost_wei"] = "0"
            self.assertEqual(exchange({"op": "submit", "quote": q}), {"error": "rejected"})

    def test_exact_decision_and_single_receipt(self):
        with _child("direct") as exchange:
            _, q = self._pair(exchange)
            self.assertEqual(q["accepted"]["height"], 1847)
            self.assertEqual(q["target"]["height"], 1895)
            self.assertIsNone(q["reward_contract"])
            self.assertEqual(len(bytes.fromhex(q["calldata"][2:])), 39_588)
            self.assertEqual(wire.summary(q, at=q["quoted_at"])["reserve_wei"], "48100000000000000")
            report = exchange({"op": "submit", "quote": q})
            cost = wire.receipt(q, report)
            self.assertTrue(cost["success"])
            self.assertEqual(report["gas_used"], 8_072_057)
            self.assertEqual(report["credited_wei"], "0")
            self.assertLess(int(cost["net_wei"]), 0)
            self.assertEqual(report["advanced"], q["target"])
