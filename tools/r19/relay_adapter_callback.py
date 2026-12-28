"""One local operator callback for the fixed compact proofnic test.

Run as a child with two binary pipes. No configurable endpoint, key, calldata,
sender or target. Each process owns an isolated loopback Anvil instance.
"""

import argparse
import json
import sys
import time
from hashlib import sha256

from eth_hash.auto import keccak

from reader.codec import blob, check, fields, parse

from . import relay_fixture as scenario
from . import relay_adapter as wire
from .annual_cost_local import THIRD, artifact, bill
from .certified_standing import APP, FEED
from .compact import pin
from .daily_cost import chain, hx, send
from .relay_adapter_local import _point
from .relay_adapter_read import STATE, Pins, _state, _view, observe, reconcile
from .sepolia import ROOT, calldata, raw
from .validator_window import parse_record

MAX_LINE = 2_113_536
RECORD_SHA = "67e775c398668b0562e5d7b06b0352ca54233122b77291f61cea262ff3308cce"
SENDER = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8"
INCLUSION = 1_793_030_460
TTL = 45
# The bootstrap covers the helper and starting state. Pin the exact local
# creation bytecode separately, including the prior-justification check.
V1_CREATION_SHA = {
    "CompactLink": "38da8d4bb9b25274b2f1f6dd711e75574a3dc6938c04f10dedf0f861c173a622",
    "LinkProofs": "a68d4df6fb13014c5c691a0dac93f28a9dd63494f55289e2beca750ca50e8875",
}


def _build(name):
    result = artifact(ROOT / "work/adapter-v1-out", name, name)
    digest = sha256(raw(result["bytecode"]["object"])).hexdigest()
    check(digest == V1_CREATION_SHA[name], "wrong local V1 build")
    return result


def _read(stream, op, key):
    line = stream.readline(MAX_LINE + 1)
    if not line:
        raise EOFError
    check(len(line) <= MAX_LINE and line.endswith(b"\n"), "invalid frame")
    obj = parse(line)
    fields(obj, "op " + key)
    check(obj["op"] == op, "unexpected message")
    return obj[key]


def _write(stream, obj):
    line = json.dumps(obj, separators=(",", ":")).encode("ascii") + b"\n"
    check(len(line) <= MAX_LINE, "reply too large")
    stream.write(line)
    stream.flush()


def _target(record, network):
    # Match the independently retained record exactly. This check is local to
    # the rehearsal. The Ethereum verifier still checks the native evidence.
    data = blob(record, 1092)
    check(sha256(data).hexdigest() == RECORD_SHA, "wrong local record")
    block = parse_record(data, network)
    return _point(block.root, keccak(data[-576:]), block.height, block.native_ms)


def _setup(rpc, start, initial):
    def code(addr):
        return keccak(raw(rpc("eth_getCode", addr, "latest")))

    check(rpc("eth_accounts")[1] == SENDER, "unexpected test sender")
    helper = _build("LinkProofs")
    verifier = _build("CompactLink")
    send(rpc, "proofs", helper["bytecode"]["object"], FEED)
    wanted = scenario.BOOTSTRAP
    check(pin(start, initial, code(hx(FEED))) == wanted, "different verifier bootstrap")
    send(rpc, "compact", calldata(verifier, "constructor", wanted, start, initial, FEED), APP)
    app = hx(APP)
    native = _view(rpc, app, "latest", "verifier", "address")
    check(_view(rpc, app, "latest", "openings", "address") == hx(FEED), "wrong proof reader")
    return Pins(
        31337,
        hx(start[-1][0]),
        app,
        hx(wanted),
        hx(code(app)),
        SENDER,
        None,
        None,
        tuple((a, hx(code(a))) for a in (native, hx(FEED))),
    )


def _intent(pins, target, proof):
    accepted = {
        "height": 1847,
        "block_root": "0x0b473ec7a221f48946b382eaaa4f180ad196da963482cbae085272a91b619d3e",
        "state_root": "0x4548c534d298f8b468019a33800e1e159ca99bff12f9fb95a2f89d548ee9b096",
        "native_time_ms": 1_793_008_800_000,
    }
    return {
        "version": 1,
        "chain_id": pins.chain_id,
        "verifier": pins.verifier,
        "bootstrap": pins.bootstrap,
        "sender": pins.sender,
        "reward_contract": pins.reward_contract,
        "accepted": accepted,
        "target": target,
        "gas_limit": 16_000_000,
        "max_fee_per_gas_wei": "3000000000",
        "max_priority_fee_per_gas_wei": "1000000000",
        "operating_cost_wei": "100000000000000",
        "min_reward_wei": "0",
        "evidence": hx(proof),
        "bounty_ids": [],
    }


def _submit(rpc, pins, latest):
    # Use only the internally retained quote in this fresh local chain.
    check(rpc("eth_chainId") == hex(31337) and pins.sender == SENDER, "wrong test context")
    tx = {
        "to": pins.verifier,
        "data": latest["calldata"],
        "value": "0x0",
        "type": "0x2",
        "gas": hex(latest["gas_limit"]),
        "maxFeePerGas": hex(int(latest["max_fee_per_gas_wei"])),
        "maxPriorityFeePerGas": hex(int(latest["max_priority_fee_per_gas_wei"])),
    }
    tx["from"] = SENDER
    balance = int(rpc("eth_getBalance", SENDER, "latest"), 16)
    rpc("evm_setNextBlockTimestamp", INCLUSION)
    tx_hash = rpc("eth_sendTransaction", tx)
    for _ in range(50):
        if rpc("eth_getTransactionReceipt", tx_hash):
            result = reconcile(rpc, pins, latest, tx_hash)
            # The fresh chain has one transaction per block and no other
            # sender activity.
            at = hex(result["block_number"])
            gas_paid = balance - int(rpc("eth_getBalance", SENDER, at), 16)
            check(gas_paid == int(wire.receipt(latest, result)["gas_cost_wei"]), "different gas charge")
            state = _view(rpc, pins.verifier, at, "latest", STATE)
            expected = latest["target"] if result["success"] else latest["accepted"]
            check(_state(state, pins.network) == expected, "different resulting checkpoint")
            return result
        time.sleep(0.05)
    raise ValueError("receipt unavailable")


def session(incoming, outgoing):
    record = _read(incoming, "quote", "record")
    start, initial, proof = scenario.checkpoint()
    target = _target(record, start[-1][0])
    with chain(timestamp=INCLUSION - 60) as rpc:
        pins = _setup(rpc, start, initial)
        intent = _intent(pins, target, proof)
        until = INCLUSION - 2 + TTL

        def sample(at, previous=None):
            rpc("evm_setNextBlockTimestamp", at)
            rpc("evm_mine")
            return observe(rpc, pins, intent, at=at, until=until, previous=previous, max_head_age=0)

        original = sample(INCLUSION - 2)
        deadline = time.monotonic() + TTL
        _write(outgoing, original)
        check(_read(incoming, "recheck", "calldata_hash") == original["calldata_hash"], "different proposal")
        check(time.monotonic() < deadline, "expired proposal")
        latest = sample(INCLUSION - 1, original)
        _write(outgoing, latest)
        submitted = _read(incoming, "submit", "quote")
        check(wire.validate(submitted, at=INCLUSION) == latest, "decision for another quote")
        again = observe(rpc, pins, intent, at=INCLUSION - 1, until=until, previous=latest, max_head_age=0)
        check(again == latest and time.monotonic() < deadline, "stale decision")
        _write(outgoing, _submit(rpc, pins, latest))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("direct",))
    args = parser.parse_args(argv)
    try:
        session(sys.stdin.buffer, sys.stdout.buffer)
    except EOFError:
        return 0
    except (OSError, ValueError, RuntimeError):
        _write(sys.stdout.buffer, {"error": "rejected"})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
