"""Drive delayed operator fixtures over actual V1 pipes, including a roster change."""

import subprocess
import sys
from contextlib import contextmanager
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import parse

from . import delay_operator as op
from . import relay_adapter as wire
from .relay_adapter_callback import MAX_LINE, _write
from .sepolia import raw

# Prague receipts for the fixed evidence and constructor pins.
DELIVERIES = {
    (86, "direct"): (
        50_596,
        10_527_073,
        "0x4e154f8e60ef6f3cd054bcd1bea91af3c760393288aae909cd9e9fd9cd3f2bcb",
    ),
    (87, "direct"): (
        50_564,
        10_543_130,
        "0xd6a1b07de90fc91ac78bc54733b8f8eb790943cf4fb2505dfdeff38bc11a6d4c",
    ),
    (362, "direct"): (
        36_036,
        6_917_126,
        "0x98ddccc55c68e52af0f0d51c173a6b02eabd6c7144b3281aff4b7f53e4fc7aef",
    ),
}


@contextmanager
def _child(epoch, mode, *, rejected=False):
    command = [sys.executable, "-B", "-m", "tools.r19.delay_operator", mode, str(epoch)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:

        def exchange(request):
            _write(child.stdin, request)
            return parse(child.stdout.readline(MAX_LINE + 1))

        try:
            yield exchange
            # A completed or rejected submission must terminate without a
            # second decision or a caller closing the input pipe.
            if child.wait(timeout=15) != int(rejected) or child.stdout.read():
                raise AssertionError("unexpected callback exit or additional reply")
        finally:
            child.stdin.close()


class DelayedOperator(TestCase):
    def test_only_fixed_sources(self):
        with self.assertRaises(ValueError):
            op.fixture(88)
        for epoch in op.FIXTURES:
            with (
                self.subTest(epoch=epoch),
                patch.dict(op.FIXTURES, {epoch: "00" * 32}),
                self.assertRaises(ValueError),
            ):
                op.fixture(epoch)
        with patch.object(op, "artifact", return_value={"bytecode": {"object": "0x0102"}}):
            for name in op.CREATION:
                with self.subTest(contract=name), self.assertRaises(ValueError):
                    op.build(name)

    def test_earlier_record_only_before_anvil(self):
        for epoch in op.FIXTURES:
            current = op.fixture(epoch)[4]
            foreign = op.fixture(87 if epoch == 86 else 86)[3]
            for supplied in (current, foreign, bytes(len(current))):
                stream = BytesIO()
                _write(stream, {"op": "quote", "record": wire.hx(supplied)})
                stream.seek(0)
                with self.subTest(epoch=epoch), patch.object(op, "chain") as local:
                    with self.assertRaises(ValueError):
                        op.session(stream, BytesIO(), epoch=epoch)
                    local.assert_not_called()

    def _offer(self, exchange, epoch, mode):
        start, _, proof, earlier, _, _ = op.fixture(epoch)
        inclusion = op.INCLUSION[epoch]
        original = exchange({"op": "quote", "record": wire.hx(earlier)})
        wire.validate(original, at=inclusion - 2)
        fresh = exchange({"op": "recheck", "calldata_hash": original["calldata_hash"]})
        summary = wire.recheck(original, fresh, at=inclusion - 1)
        self.assertEqual(summary["reserve_wei"], "48100000000000000")
        self.assertEqual(summary["value_wei"], "0")
        self.assertEqual(fresh["chain_id"], 31337)
        self.assertEqual(fresh["bootstrap"], wire.hx(op.BOOTSTRAP))
        self.assertEqual((fresh["accepted"], fresh["target"]), op.points(start, earlier, epoch))
        self.assertEqual(fresh["accepted"]["height"], 2477 if epoch == 362 else 0)
        self.assertEqual(fresh["target"]["height"], {86: 688, 87: 695, 362: 2531}[epoch])
        self.assertEqual(
            inclusion * 1000 - fresh["target"]["native_time_ms"],
            {86: 1_260_000, 87: 1_500_000, 362: 780_000}[epoch],
        )
        self.assertEqual(wire.unpack(fresh), (wire.hx(proof), []))
        self.assertEqual((original["quoted_at"], fresh["quoted_at"]), (inclusion - 2, inclusion - 1))
        self.assertLess(original["observed_block"], fresh["observed_block"])
        self.assertEqual(fresh["valid_until"], inclusion + 43)
        wire.validate(fresh, at=fresh["valid_until"] - 1)
        with self.assertRaises(ValueError):
            wire.validate(fresh, at=fresh["valid_until"])
        return original, fresh

    def test_deliveries(self):
        for (epoch, mode), (size, gas, digest) in DELIVERIES.items():
            with self.subTest(epoch=epoch, mode=mode), _child(epoch, mode) as exchange:
                _, q = self._offer(exchange, epoch, mode)
                self.assertEqual(len(raw(q["calldata"])), size)
                self.assertEqual(q["calldata_hash"], digest)
                self.assertEqual(q["min_reward_wei"], "0")
                receipt = exchange({"op": "submit", "quote": q})
                cost = wire.receipt(q, receipt)
                self.assertTrue(cost["success"])
                self.assertEqual(receipt["advanced"], q["target"])
                self.assertEqual(receipt["credited_wei"], "0")
                self.assertEqual(receipt["gas_used"], gas)
                self.assertLess(gas, q["gas_limit"])
                self.assertLess(int(cost["net_wei"]), 0)

    def test_unchecked_or_changed_quote_refused(self):
        for epoch in op.FIXTURES:
            with (
                self.subTest(epoch=epoch),
                _child(epoch, "direct", rejected=True) as exchange,
            ):
                original, fresh = self._offer(exchange, epoch, "direct")
                bad = original if epoch != 87 else {**fresh, "valid_until": op.INCLUSION[epoch] + 44}
                self.assertEqual(exchange({"op": "submit", "quote": bad}), {"error": "rejected"})

    def test_rollover_requires_old_proof_and_exact_start(self):
        start, _, proof, record, _, _ = op.fixture(362)
        at = op.INCLUSION[362]
        a, target = op.points(start, record, 362)
        with (
            patch.object(op.pair, "PREDECESSOR_SHA", "ff" * 32),
            self.assertRaises(ValueError),
        ):
            op.pair.predecessor()
        with op.chain(timestamp=at - 60) as rpc:
            # Only the genesis setup, without anybody submitting the predecessor.
            pins = op.setup(rpc, start, target, op.INCLUSION[86])
            intent = op.stock.terms(pins, a, target, proof)
            op.costs._mine(rpc, at - 2)
            with self.assertRaisesRegex(ValueError, "different starting checkpoint"):
                op.observe(rpc, pins, intent, at=at - 2, until=at + 43, max_head_age=0)
    def test_different_payload_refused(self):
        with _child(86, "direct", rejected=True) as exchange:
            q = exchange({"op": "quote", "record": wire.hx(op.fixture(86)[3])})
            self.assertNotEqual(q["calldata_hash"], DELIVERIES[87, "direct"][2])
            message = {"op": "recheck", "calldata_hash": DELIVERIES[87, "direct"][2]}
            self.assertEqual(exchange(message), {"error": "rejected"})
