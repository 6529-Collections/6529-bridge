"""Relay quote and receipt interoperability without a running chain."""

import tempfile
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest import TestCase

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import blob

from . import relay_adapter as wire
from . import relay_adapter_read as reader


class WireTests(TestCase):
    def setUp(self):
        self.example = wire.example()
        self.q = self.example["quote"]
        self.at = self.example["recheck"]["quoted_at"]

    def test_solidity_encoding_and_reserve(self):
        digest = "af453af9ae61109a3a09c742b41ee090465c44b68a2d3f31318c8937b650228d"
        ex = wire.example()
        q = ex["quote"]
        self.assertEqual(q["calldata_hash"], "0x" + digest)
        self.assertEqual(len(blob(q["calldata"], None)), 100)
        self.assertEqual(wire.unpack(q), (ex["intent"]["evidence"], ex["intent"]["bounty_ids"]))
        self.assertEqual(
            wire.recheck(q, ex["recheck"], at=self.at),
            {
                "to": q["reward_contract"] or q["verifier"],
                "value_wei": "0",
                "calldata_hash": "0x" + digest,
                "reserve_wei": "1600000000000000",
                "net_at_floor_wei": "-1600000000000000",
            },
        )
        self.assertEqual(
            wire.receipt(q, ex["receipt"])["net_wei"], "-620000000000000"
        )

    def test_duplicate_keys_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.json"
            path.write_bytes(b'{"version": 1, "version": 1}')
            with self.assertRaisesRegex(ValueError, "duplicate"):
                wire.read(path)

    def test_fields_ranges_and_wire_canonicality(self):
        for change in [
            {"chain_id": True},
            {"version": 2},
            {"gas_limit": 0},
            {"gas_limit": 1 << 64},
            {"bootstrap": self.q["bootstrap"].upper()},
            {"bootstrap": "0x" + "00" * 32},
            {"observed_block": -1},
            {"max_fee_per_gas_wei": "5000"},
            {"max_priority_fee_per_gas_wei": "00"},
            {"operating_cost_wei": 1},
            {"operating_cost_wei": str((1 << 128) - 1)},
            {"min_reward_wei": "-1"},
            {"min_reward_wei": "٤"},
            {"sender": self.q["verifier"]},
            {"value_wei": "0"},
            {"target": dict(self.q["target"], native_time_ms=1)},
            {"target": self.q["accepted"]},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                wire.validate(dict(self.q, **change))

    def test_direct_only_and_canonical_call(self):
        q = self.q
        for ids in [["0"], [1], ["1", "1"], ["2", "1"], [str(1 << 256)], [str(i) for i in range(1, 34)]]:
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                wire.quote(dict(self.example["intent"], bounty_ids=ids), self.example["observation"])
        data = blob(q["calldata"], None)
        variants = [
            b"",
            data[:-1],
            data + bytes(32),
            bytes(4) + data[4:],
            data[:4] + bytes(32) + data[36:],
            data[:164] + bytes([255]) * 32 + data[196:],
        ]
        for v in variants:
            with self.subTest(length=len(v)), self.assertRaises(ValueError):
                wire.validate(dict(q, calldata=wire.hx(v), calldata_hash=wire.hx(keccak(v))))
        for change in [{"min_reward_wei": "1"}, {"reward_contract": q["sender"]}, {"calldata_hash": q["bootstrap"]}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                wire.validate(dict(q, **change))

    def test_recheck_both_windows_and_immutable_limits(self):
        fresh = self.example["recheck"]
        self.assertEqual(wire.recheck(self.q, fresh, at=self.at), wire.summary(fresh, at=self.at))
        for at in (self.at - 1, fresh["valid_until"]):
            with self.assertRaises(ValueError):
                wire.recheck(self.q, fresh, at=at)
        for change in [
            {"quoted_at": 0},
            {"valid_until": fresh["valid_until"] - 1},
            {"valid_until": fresh["valid_until"] + 1},
            {"observed_block": 41},
            {"observed_block": 42},
            {"observed_hash": self.q["observed_hash"]},
            {"operating_cost_wei": "1"},
            {"sender": "0x" + "65" * 20},
            {"target": dict(fresh["target"], height=400)},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                wire.recheck(self.q, dict(fresh, **change), at=self.at)

    def test_receipt_cannot_lose_failed_gas_or_invent_credit(self):
        paid = self.example["receipt"]
        lost = dict(paid, success=False, advanced=None, credited_wei="0")
        self.assertEqual(wire.receipt(self.q, lost)["net_wei"], "-620000000000000")
        for change in [
            {"advanced": None},
            {"advanced": self.q["accepted"]},
            {"success": 1},
            {"success": False},
            {"credited_wei": "1"},
            {"gas_used": 300001},
            {"effective_gas_price_wei": "5000000001"},
            {"chain_id": 1},
            {"block_number": 42},
            {"tx_hash": "0x" + "00" * 32},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                wire.receipt(self.q, dict(paid, **change))
        direct = wire.example()
        with self.assertRaises(ValueError):
            wire.receipt(direct["quote"], dict(direct["receipt"], credited_wei="1"))


def word(n):
    return wire.hx(n.to_bytes(32, "big"))


def abi(types, *values):
    return wire.hx(encode(types, values))


class RecordedProvider:
    """Toy RPC observations with no signatures, private keys or side effects."""

    def __init__(self):
        ex = wire.example()
        self.intent = ex["intent"]
        q = self.q = ex["quote"]
        r = self.report = ex["receipt"]
        self.at = q["quoted_at"]
        self.until = q["valid_until"]
        digest = wire.hx(keccak(b"local"))
        p = self.pins = reader.Pins(
            31337, word(6529), q["verifier"], q["bootstrap"], digest, q["sender"], None, None
        )

        def state(row):
            return (
                blob(p.network),
                blob(row["block_root"]),
                blob(row["state_root"]),
                1,
                8,
                row["height"],
                row["native_time_ms"],
                7,
                bytes(32),
                bytes(32),
                bytes(32),
                1,
            )

        self.old = state(q["accepted"])
        self.new = state(q["target"])
        self.calls = {
            "bootstrap()": abi(["bytes32"], blob(p.bootstrap)),
            "latest()": abi([reader.STATE], self.old),
            "advance(bytes)": abi([reader.STATE], self.new),
        }
        self.start = {
            "number": "0x2a",
            "hash": q["observed_hash"],
            "timestamp": hex(self.at),
            "gasLimit": hex(30_000_000),
            "baseFeePerGas": hex(10**9),
        }
        self.inclusion = {
            "number": "0x2c",
            "hash": r["block_hash"],
            "baseFeePerGas": hex(10**9),
            "transactions": [r["tx_hash"]],
        }
        included = {"transactionIndex": "0x0", "blockNumber": "0x2c", "blockHash": r["block_hash"]}
        origin = {"from": p.sender, "to": p.verifier}
        self.tx = dict(
            included,
            **origin,
            hash=r["tx_hash"],
            type="0x2",
            value="0x0",
            gas=hex(q["gas_limit"]),
            input=q["calldata"],
            chainId=hex(31337),
            maxFeePerGas=hex(5 * 10**9),
            maxPriorityFeePerGas=hex(10**9),
            accessList=[],
        )
        log = dict(included, transactionHash=r["tx_hash"])
        target = q["target"]
        fields = [target["block_root"], word(target["height"])]
        self.advanced = dict(
            log,
            address=p.verifier,
            topics=[reader.ADVANCED, *fields],
            data=abi(["bytes32", "uint64"], self.new[2], self.new[6]),
        )
        self.receipt = dict(
            log,
            **origin,
            status="0x1",
            gasUsed=hex(r["gas_used"]),
            effectiveGasPrice=hex(2 * 10**9),
            logs=[self.advanced],
        )

    def __call__(self, method, *args):
        if method == "eth_chainId":
            return hex(31337)
        if method == "eth_getCode":
            return wire.hx(b"local")
        if method == "eth_getBlockByNumber":
            return {"latest": self.start, "0x2a": self.start, "0x2c": self.inclusion}[args[0]]
        if method == "eth_getTransactionByHash":
            return self.tx
        if method == "eth_getTransactionReceipt":
            return self.receipt
        if method == "eth_call":
            request, _ = args
            for name, data in self.calls.items():
                if request["data"].startswith(wire.hx(keccak(name.encode())[:4])):
                    return data
        raise AssertionError("unexpected provider call")


class ReadTests(TestCase):
    def setUp(self):
        self.rpc = RecordedProvider()

    def simulate(self):
        p = self.rpc
        return reader.observe(p, p.pins, p.intent, at=p.at, until=p.until)

    def reconcile(self):
        p = self.rpc
        return reader.reconcile(p, p.pins, p.q, p.report["tx_hash"])

    def test_direct_quote_and_delivery(self):
        self.assertEqual(self.simulate(), self.rpc.q)
        self.assertEqual(self.reconcile(), self.rpc.report)

    def test_canonical_unsigned_rpc_quantities(self):
        self.assertEqual(reader._quantity("0x0"), 0)
        self.assertEqual(reader._quantity("0x1f"), 31)
        for value in ("-0x1", "+0x1", "0XFF", "0x00", "0x1F", "0x" + "1" * 65, 12, False):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reader._quantity(value)

    def test_destination_age_is_an_operator_choice(self):
        p = self.rpc
        p.start["timestamp"] = hex(p.at - 9)
        self.assertEqual(self.simulate(), p.q)
        permitted = reader.observe(p, p.pins, p.intent, at=p.at, until=p.until, max_head_age=9)
        self.assertEqual(permitted, p.q)
        with self.assertRaisesRegex(ValueError, "stale destination"):
            reader.observe(p, p.pins, p.intent, at=p.at, until=p.until, max_head_age=8)
        p.start["timestamp"] = hex(p.at + 1)
        with self.assertRaisesRegex(ValueError, "future destination"):
            self.simulate()

    def test_dependency_pin_checked_for_quote_and_inclusion(self):
        p = self.rpc
        address = "0x" + "72" * 20
        p.pins = replace(p.pins, dependencies=((address, word(5)),))
        for action in (self.simulate, self.reconcile):
            with self.assertRaisesRegex(ValueError, "different contract code"):
                action()
        p.pins = replace(p.pins, dependencies=((address, p.pins.verifier_code_hash),))
        self.assertEqual(self.simulate(), p.q)
        p.calls["latest()"] = abi([reader.STATE], p.new)
        with self.assertRaisesRegex(ValueError, "different observed checkpoint"):
            self.reconcile()

    def test_runtime_and_immutable_pins(self):
        p = self.rpc
        original = p.pins
        for change in [
            {"chain_id": 2},
            {"network": word(5)},
            {"reward_code_hash": word(2)},
            {"verifier_code_hash": word(4)},
            {"sender": original.verifier},
        ]:
            p.pins = replace(original, **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.simulate()
        p.pins = original
        for name, value in (
            ("bootstrap()", word(1)),
            ("latest()", abi([reader.STATE], p.new)),
            ("advance(bytes)", abi([reader.STATE], p.old)),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                p.calls = {**RecordedProvider().calls, name: value}
                self.simulate()

    def test_receipt_and_advanced_event_match(self):
        for subject, changes in (
            ("tx", [{"input": "0x"}, {"value": "0x1"}, {"gas": "0x10"}, {"chainId": "0x1"}]),
            ("start", [{"hash": word(1)}]),
            ("inclusion", [{"transactions": []}, {"hash": word(1)}, {"baseFeePerGas": "0x12"}]),
            ("receipt", [{"status": "0x0"}, {"logs": []}]),
            ("advanced", [{"removed": True}, {"blockNumber": "0x1"}, {"data": word(1)}]),
        ):
            for change in changes:
                self.rpc = RecordedProvider()
                getattr(self.rpc, subject).update(change)
                with self.subTest(subject=subject, change=change), self.assertRaises(ValueError):
                    self.reconcile()
        for log in ("advanced",):
            self.rpc = RecordedProvider()
            self.rpc.receipt["logs"].append(deepcopy(getattr(self.rpc, log)))
            with self.assertRaises(ValueError):
                self.reconcile()
