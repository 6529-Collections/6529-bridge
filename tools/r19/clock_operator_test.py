"""Test the fixed, private 30-second example and both local operator exchanges."""

from dataclasses import replace
from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import patch

from eth_abi import encode
from eth_hash.auto import keccak

from . import clock_operator as op
from . import clock_pair as pair
from . import relay_adapter as wire
from .relay_adapter_callback_test import _child
from .sepolia import raw


class EmptyBoundary(TestCase):
    def test_signed_previous_block_at_current_epoch(self):
        saved = pair.EMPTY_START.read_bytes()
        self.assertEqual(sha256(saved).hexdigest(), "c5cecfa43ce2c381a584e49e1fa6e466711c5bf70726e475ff05e547e4754a5d")
        profile = json.loads(saved)
        network = bytes.fromhex("ef72f355ca5fb2e91dfa29b59ddbf07b025fc90c0de8a77325918d5b3d4b2fb8")
        e = pair.local(raw(profile["earlier"]), network, 54, slot_ms=300_000)
        cur = raw(profile["current"])
        c = pair.local(cur, network, 55, slot_ms=300_000, allow_empty_start=True)
        self.assertEqual(c.root.hex(), "c47a7cd1d9242318f1ca4c67c8b53cfdd71eb2a72fd55bcd8d2d8acf3c47df46")
        self.assertEqual((e.height, e.slot, c.height, c.slot), (379, 432, 386, 439))
        self.assertEqual(c.native_ms - e.native_ms, 2_100_000)
        pair.continuity(e, c, raw(profile["path"]))
        with self.assertRaises(ValueError):
            pair.local(cur, network, 55, slot_ms=300_000)
        with self.assertRaises(ValueError):
            pair.local(cur, network, 55, allow_empty_start=True)
        with self.assertRaises(ValueError):
            pair.local(cur, network, 56, slot_ms=300_000, allow_empty_start=True)


def changed(data, index):
    row = bytearray(data)
    row[index] ^= 1
    return bytes(row)


class StockPair(TestCase):
    @classmethod
    def setUpClass(cls):
        start, anchor, proof, earlier, current, path = op.fixture()
        cls.start, cls.anchor, cls.proof = start, anchor, proof
        cls.earlier, cls.current, cls.path = earlier, current, path
        cls.network = start[-1][0]
        cls.e = pair.local(earlier, cls.network, 6)
        cls.c = pair.local(current, cls.network, 7)

    def test_native_clock_and_distinct_roots(self):
        self.assertEqual(self.e.slot, self.e.height)
        self.assertEqual(self.c.slot, self.c.height)
        self.assertEqual((self.e.height, self.c.height), (48, 56))
        self.assertEqual(pair.TERMINAL, 1_792_456_560)
        self.assertEqual(self.c.native_ms - self.e.native_ms, 240_000)
        self.assertEqual(pair.TERMINAL * 1000 - self.c.native_ms, 480_000)
        self.assertNotEqual(self.e.root, self.c.root)
        self.assertEqual(self.path[34:66], self.e.root)
        self.assertTrue(any(self.c.words[16]))
        self.assertEqual(self.anchor, (bytes(32), self.start[-1]))
        self.assertEqual(pair.pin(self.start, self.anchor, pair.HELPER), pair.BOOTSTRAP)
        accepted, target = op.points(self.start, self.earlier)
        self.assertEqual(accepted["height"], 0)
        self.assertTrue(all(int(accepted[k], 16) for k in ("block_root", "state_root")))
        self.assertEqual(target["state_root"], wire.hx(keccak(self.earlier[-576:])))
        self.assertEqual(target["block_root"], wire.hx(self.e.root))

    def test_only_the_given_pair_and_source(self):
        with self.assertRaises(ValueError):
            pair.local(self.earlier, changed(self.network, 0), 6)
        for e, c in (
            (self.current, self.earlier), (self.earlier, self.earlier),
            (changed(self.earlier, 16), self.current), (self.earlier, changed(self.current, -1)),
        ):
            body = encode(pair.TYPES, [self.start, self.anchor, self.proof, e, c, self.path])
            with self.assertRaises(ValueError):
                pair.parse(body)
        with self.assertRaises(ValueError):
            pair.parse(pair.FIXTURE.read_bytes() + bytes(32))

    def test_successor_and_branch(self):
        pair.continuity(self.e, self.c, self.path)
        for pos in (0, 1, 2, 10, 34, 65, 129, 130, 162, 166, 167, -1):
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                pair.continuity(self.e, self.c, changed(self.path, pos))
        for witness in (self.path[:-32], self.path[:167], self.path + bytes(32), b"\1\0"):
            with self.assertRaises(ValueError):
                pair.continuity(self.e, self.c, witness)
        for e, c in (
            (replace(self.e, height=47), self.c), (self.e, replace(self.c, height=57)),
            (self.c, self.e), (self.e, self.e), (self.e, replace(self.c, network=bytes(32))),
            (self.e, replace(self.c, words=self.e.words)),
        ):
            with self.assertRaises(ValueError):
                pair.continuity(e, c, self.path)

    def test_changed_artifact_or_fixture(self):
        with patch.object(op, "FIXTURE_SHA", "00" * 32), self.assertRaises(ValueError):
            op.fixture()
        with patch.object(op, "artifact", return_value={"bytecode": {"object": "0x0001"}}):
            for name in op.CREATION:
                with self.assertRaises(ValueError):
                    op.build(name)

    def test_current_record_is_not_the_offered_record(self):
        with _child("direct", stock=True, rejected=True) as exchange:
            self.assertEqual(exchange({"op": "quote", "record": wire.hx(self.current)}), {"error": "rejected"})

    def _offer(self, exchange):
        q = exchange({"op": "quote", "record": wire.hx(self.earlier)})
        wire.validate(q, at=op.INCLUSION - 2)
        self.assertEqual(q["quoted_at"], op.INCLUSION - 2)
        self.assertEqual(q["chain_id"], 31337)
        self.assertEqual(q["bootstrap"], wire.hx(pair.BOOTSTRAP))
        self.assertEqual((q["accepted"], q["target"]), op.points(self.start, self.earlier))
        fresh = exchange({"op": "recheck", "calldata_hash": q["calldata_hash"]})
        quote = wire.recheck(q, fresh, at=op.INCLUSION - 1)
        self.assertEqual(fresh["quoted_at"], op.INCLUSION - 1)
        self.assertEqual(quote["reserve_wei"], "48100000000000000")
        self.assertEqual(quote["value_wei"], "0")
        self.assertLess(q["observed_block"], fresh["observed_block"])
        with self.assertRaises(ValueError):
            wire.validate(fresh, at=fresh["valid_until"])
        return q, fresh

    def test_only_the_rechecked_quote_can_submit(self):
        with _child("direct", stock=True, rejected=True) as exchange:
            old, _ = self._offer(exchange)
            self.assertEqual(exchange({"op": "submit", "quote": old}), {"error": "rejected"})

    def test_direct_delivery(self):
        with _child("direct", stock=True) as exchange:
            _, q = self._offer(exchange)
            self.assertEqual(wire.unpack(q), (wire.hx(self.proof), []))
            self.assertEqual(len(raw(q["calldata"])), 33_668)
            self.assertEqual(q["calldata_hash"],
                             "0x3b6ccf1c6385210eed215503870977de01de6a301cba8b9d810a2e8386eef18f")
            self.assertEqual(q["min_reward_wei"], "0")
            report = exchange({"op": "submit", "quote": q})
            cost = wire.receipt(q, report)
            self.assertTrue(cost["success"])
            self.assertEqual(report["gas_used"], 7_012_022)
            self.assertLess(report["gas_used"], q["gas_limit"])
            self.assertEqual(report["credited_wei"], "0")
            self.assertLess(int(cost["net_wei"]), 0)
            self.assertEqual(report["advanced"], q["target"])
