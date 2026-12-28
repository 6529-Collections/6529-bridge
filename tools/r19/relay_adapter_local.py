"""Check an operator relay on fresh, local Anvil instances with synthetic balances.

Run the reference verifier over the signed 327-block fixture.
There is deliberately no RPC, key, wallet or payload option.
"""

import argparse
import json
import time
from collections import Counter
from dataclasses import replace
from hashlib import sha256

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check

from . import native_relay
from . import relay_adapter as wire
from .daily_cost import chain
from .native_fixture import FIRST, TYPES
from .relay_adapter_read import STATE, Pins, _view, observe, reconcile
from .sepolia import ROOT, calldata, raw


def _artifact(name):
    return json.loads((ROOT / "work/adapter-out" / name).read_bytes())


def _point(block, state, height, stamp):
    return {"height": height, "block_root": wire.hx(block), "state_root": wire.hx(state), "native_time_ms": stamp}


def _native(submit, timing):
    native = _artifact("NativeRelay.sol/NativeRelay.json")
    app = _artifact("ReferenceBridge.sol/ReferenceBridge.json")
    data = (ROOT / "fixtures/r19/native-votes.abi").read_bytes()
    check(
        sha256(data).hexdigest() == "b8fbc7a668416ce7a44808b53bbcc96b32b85e11ba142556dc62dabb2e4077e2",
        "different signed history",
    )
    anchor, roster, changed, frames, facts = decode(TYPES, data)
    check(native_relay.pin(anchor) == FIRST and len(frames) == 327, "different anchor")
    source = submit("deploy_source", calldata(native, "constructor", FIRST, anchor))
    bridge = submit("deploy_verifier", calldata(app, "constructor", source, FIRST))

    def advance(previous, suffix, height, paths):
        fields = frames[height - 1][1]
        header = paths[0][6:38]
        state = keccak(encode(["bytes32", native_relay.STATE], [keccak(b"6529.State.v2"), fields]))
        block = keccak(
            encode(["bytes32", "uint16", "bytes32", "bytes32"], [keccak(b"6529.BlockRoot.v1"), 1, state, header])
        )
        proof = encode(
            ["bytes32", native_relay.FRAME + "[]", native_relay.STATE, "bytes32"],
            [previous, suffix, fields, header],
        )
        return _point(block, state, height, fields[3]), proof

    submit("initial_roster", calldata(native, "openRoster", 20746, roster), to=source)
    for i in range(0, 36, 12):
        submit("initial_history", calldata(native, "relay", frames[i : i + 12]), to=source)
    a, start = advance(bytes(32), frames[36:40], 24, facts[0][1])
    submit("initial_advance", calldata(app, "advance", start), to=bridge)
    # These transactions advance the source only. Include their cost in
    # comparisons even though the application observes only A and E.
    for i in range(40, 316, 12):
        if i == 280:
            submit("next_roster", calldata(native, "openRoster", 20747, changed), to=source)
        submit("intervening_history", calldata(native, "relay", frames[i : i + 12]), to=source)
    start_ns = time.perf_counter_ns()
    e, evidence = advance(raw(a["block_root"]), frames[316:], 311, facts[3][1])
    timing["encode_tail"] = (time.perf_counter_ns() - start_ns) // 1000
    return FIRST, anchor[-1][0], bridge, a, e, evidence


def _checkpoint(rpc, pins):
    row = _view(rpc, pins.verifier, "latest", "latest", STATE)
    continuation = keccak(
        encode(
            ["bytes32"] * 3 + ["uint64", "bytes32", "bytes32"],
            [raw(pins.bootstrap), row[1], row[2], row[3], row[9], row[8]],
        )
    )
    check(row[10] == continuation, "wrong state continuation")
    return [wire.hx(v) if isinstance(v, bytes) else v for v in row]


def exercise(*, include_wire=False):
    # Align the synthetic destination clock with the last finalized source
    # record plus its sixteen-slot wait. This is not measured inclusion time.
    stamp = 20746 * 86400 + 312 * 300
    lag = 16 * 300
    with chain(timestamp=stamp + lag) as rpc:
        sponsor, sender, first = rpc("eth_accounts")[:3]
        gas, sizes, fees = Counter(), Counter(), Counter()
        timing = {}

        def now():
            return int(rpc("eth_getBlockByNumber", "latest", False)["timestamp"], 16)

        def submit(label, data, *, account=sponsor, to=None, value=0, limit=16_000_000, success=True):
            check(
                rpc("eth_chainId") == hex(31337) and account in (sponsor, sender, first),
                "expected local test chain and test sender",
            )
            tx = {
                "data": data,
                "gas": hex(limit),
                "value": hex(value),
                "type": "0x2",
                "maxFeePerGas": hex(3_000_000_000),
                "maxPriorityFeePerGas": hex(1_000_000_000),
            }
            tx["from"] = account
            if to:
                tx["to"] = to
            dispatch = time.perf_counter_ns()
            tx_hash = rpc("eth_sendTransaction", tx)
            acknowledged = time.perf_counter_ns()
            for _ in range(50):
                rec = rpc("eth_getTransactionReceipt", tx_hash)
                if rec:
                    break
                time.sleep(0.1)
            check(rec and rec["status"] == hex(int(success)), "unexpected local result at " + label)
            if label == "delivery":
                timing["local_send_rpc"] = (acknowledged - dispatch) // 1000
                timing["local_receipt_poll"] = (time.perf_counter_ns() - acknowledged) // 1000
            gas[label] += int(rec["gasUsed"], 16)
            sizes[label] += len(raw(data))
            fees[label] += int(rec["gasUsed"], 16) * int(rec["effectiveGasPrice"], 16)
            return rec["contractAddress"] if to is None else tx_hash

        def code_hash(addr):
            return wire.hx(keccak(raw(rpc("eth_getCode", addr, "latest"))))

        setup = _native(submit, timing)
        pin, network, bridge, accepted, target, evidence = setup
        check(target["native_time_ms"] == stamp * 1000, "wrong clock basis")
        pins = Pins(
            31337,
            wire.hx(network),
            bridge,
            wire.hx(pin),
            code_hash(bridge),
            sender,
            None,
            None,
        )
        source = _view(rpc, bridge, "latest", "source", "address")
        helper = _view(rpc, source, "latest", "verifier", "address")
        pins = replace(pins, dependencies=((source, code_hash(source)), (helper, code_hash(helper))))
        start = _checkpoint(rpc, pins)
        intent = {
            "version": 1,
            "chain_id": 31337,
            "verifier": bridge,
            "bootstrap": pins.bootstrap,
            "sender": sender,
            "reward_contract": None,
            "accepted": accepted,
            "target": target,
            "gas_limit": 16_000_000,
            "max_fee_per_gas_wei": "3000000000",
            "max_priority_fee_per_gas_wei": "1000000000",
            "operating_cost_wei": str(10**13),
            "min_reward_wei": "0",
            "evidence": wire.hx(evidence),
            "bounty_ids": [],
        }

        # A first operator simulates successfully, then stops before sending.
        first_intent = dict(intent, sender=first, operating_cost_wei=str(10**13))
        abandoned = observe(rpc, replace(pins, sender=first), first_intent, at=now(), until=now() + 45)
        at = now()
        start_ns = time.perf_counter_ns()
        original = observe(rpc, pins, intent, at=at, until=at + 45)
        timing["replacement_quote"] = (time.perf_counter_ns() - start_ns) // 1000
        rpc("evm_mine")
        start_ns = time.perf_counter_ns()
        q = observe(rpc, pins, intent, at=now(), until=at + 45, previous=original)
        timing["replacement_recheck"] = (time.perf_counter_ns() - start_ns) // 1000
        to = bridge
        check(abandoned["sender"] != sender and abandoned["calldata"] == q["calldata"], "different delivery")
        txid = submit("delivery", q["calldata"], account=sender, to=to, limit=q["gas_limit"])
        start_ns = time.perf_counter_ns()
        result = reconcile(rpc, pins, q, txid)
        timing["local_reconcile"] = (time.perf_counter_ns() - start_ns) // 1000
        expected = 0
        check(result["credited_wei"] == str(expected), "different aggregate credit")
        # A repeated delivery can consume gas, but cannot advance or pay.
        duplicate = submit("duplicate", q["calldata"], account=sender, to=to, limit=q["gas_limit"], success=False)
        failed = reconcile(rpc, pins, q, duplicate)
        check(
            not failed["success"] and failed["advanced"] is None and failed["credited_wei"] == "0",
            "duplicate delivery was accepted",
        )
        report = {
            "gas": gas,
            "sizes": sizes,
            "local_us": timing,
            "credited_wei": result["credited_wei"],
            "target": target,
            "calldata_hash": q["calldata_hash"],
            "net_delivery_only_wei": wire.receipt(q, result)["net_wei"],
        }
        if include_wire:
            report["wire"] = {
                "pins": vars(pins),
                "abandoned": abandoned,
                "quote": original,
                "recheck": q,
                "receipt": result,
                "duplicate": failed,
            }
            report["states"] = {
                "bootstrap": pins.bootstrap,
                "accepted": start,
                "target": _checkpoint(rpc, pins),
                "throughSlot": _view(rpc, source, "latest", "slot", "uint64"),
            }
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--include-wire", action="store_true", help="Include local quotes and receipt reports")
    options = vars(parser.parse_args())
    print(json.dumps({"direct": exercise(**options)}, indent=2))
