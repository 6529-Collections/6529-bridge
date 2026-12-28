"""Run one fixed delayed native exchange on a fresh loopback 31337 chain.

The operator supplies the earlier finalized record. The local pair includes
the current record and its continuity path. Only the earlier record is offered.
There are no endpoint, wallet, payload, timestamp or file options.
"""

import argparse
import sys
import time
from hashlib import sha256

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check

from . import clock_cost as costs
from . import clock_operator as stock
from . import clock_pair as base
from . import delay_pair as pair
from . import native_relay as native
from . import relay_adapter as wire
from .annual_cost_local import THIRD, artifact, bill
from .certified_standing import APP, FEED
from .daily_cost import chain, hx, send
from .relay_adapter_callback import SENDER, TTL, _read, _write
from .relay_adapter_local import _point
from .relay_adapter_read import STATE, Pins, _event, _state, _view, observe, reconcile
from .sepolia import ROOT, calldata, raw

ARTIFACTS = ROOT / "work/delay-operator-out"
CREATION = {
    "DelayedClock": "ddcfbec8bfedb5d20a143f40e7065bfab324b6c8f82c67359249fb95a0263e33",
    "DelayOpenings": "9f449b6a2de6ed621fb15fb3960002947d72b761989b18d9f57fd7a575e8b098",
}
FIXTURES = {
    86: "6f4dc210d5174cc6f0abe1210ac58aab0ab149494e2c187fe148b7584fb1f7d4",
    87: "453f47f8d30ee7f1dc18469057607c877f080c48966367c5f1725aaf1aac7fe4",
    362: "b15d0404602a0fd06179bdc57c4c0418bf4ad7cd7bf77fcd5453e7d52b4bbabb",
}
BOOTSTRAP = bytes.fromhex("7a4b5870fdc0db1ec23b5963a2c555a4a08fc63696ade0499c7493b88a708014")
HELPER = bytes.fromhex("edc23ed5ebd4d5eb4e5b71abf845e1cd855ee61dc61a9d9953133d640ca09688")
AGE_MS = 1_530_000
INCLUSION = {86: 1_792_476_300, 87: 1_792_476_780, 362: 1_792_542_060}
OLD_ROOT = bytes.fromhex("11010e63a3c84bb8fc06b3e01d2f8a522b65f3cadf798f9a7d9fb2e94175efd8")
OLD_STATE = bytes.fromhex("c0fef037f2b230682014bd8c002cf2a98efc5b3a6cf6b8b8749ce97925efa1ff")
NEXT = bytes.fromhex("7018450e350d56a4d92ca696eb1468b006a26b590338759e9b187510a712e207")


def previous():
    return _point(OLD_ROOT, OLD_STATE, 2477, 1_792_539_360_000)


def fixture(epoch):
    check(epoch in FIXTURES, "unsupported epoch")
    data = pair.fixture(epoch).read_bytes()
    check(sha256(data).hexdigest() == FIXTURES[epoch], "different delayed fixture")
    return pair.parse(data, epoch)


def build(name):
    obj = artifact(ARTIFACTS, name, name)
    check(
        sha256(raw(obj["bytecode"]["object"])).hexdigest() == CREATION[name],
        "different delayed build",
    )
    return obj


def points(start, record, epoch):
    e = base.local(record, start[-1][0], epoch)
    state = keccak(encode(["bytes32", native.STATE], [keccak(b"6529.State.v2"), start[-1]]))
    return (
        previous() if epoch == 362 else _point(start[2], state, 0, base.T0 * 1000),
        _point(e.root, keccak(record[-576:]), e.height, e.native_ms),
    )


def expiry(inclusion):
    until = inclusion - 2 + TTL
    check(inclusion < until, "no inclusion window")
    return until


def setup(rpc, start, target, inclusion):
    def code(address):
        return hx(keccak(raw(rpc("eth_getCode", address, "latest"))))

    check(
        rpc("eth_chainId") == hex(31337) and rpc("eth_accounts")[1] == SENDER,
        "wrong test chain",
    )
    send(rpc, "helper", build("DelayOpenings")["bytecode"]["object"], FEED)
    check(code(hx(FEED)) == hx(HELPER), "wrong helper")
    send(
        rpc,
        "verifier",
        calldata(build("DelayedClock"), "constructor", start, FEED),
        APP,
    )
    verifier = _view(rpc, hx(APP), "latest", "verifier", "address")
    check(
        _view(rpc, hx(APP), "latest", "openings", "address") == hx(FEED)
        and _view(rpc, hx(APP), "latest", "bootstrap", "bytes32") == BOOTSTRAP,
        "wrong delayed dependencies",
    )
    if inclusion == INCLUSION[362]:
        # A different relayer proves the last old-day state from genesis.
        # Its ordinary native evidence must authorize the new weights.
        bill(
            rpc,
            calldata(build("DelayedClock"), "advance", pair.predecessor()),
            APP,
            seat=2,
        )
        old = _view(rpc, hx(APP), "latest", "latest", STATE)
        check(
            _state(old, hx(start[-1][0])) == previous()
            and old[3:5] == (354, 2832)
            and _view(rpc, hx(APP), "latest", "authorized", "bytes32", ["uint32"], [20747]) == NEXT,
            "different prior authorization",
        )
    return Pins(
        31337,
        hx(start[-1][0]),
        hx(APP),
        hx(BOOTSTRAP),
        code(hx(APP)),
        SENDER,
        None,
        None,
        tuple((a, code(a)) for a in (verifier, hx(FEED))),
    )


def _support(logs, epoch, root):
    """Match both delayed events to E. Only the verifier judges native eligibility."""

    def topic(value):
        return hx(value.to_bytes(32, "big"))

    realized = hx(keccak(b"Realized(uint64,bytes32,uint64,bytes32)"))
    endorsed = hx(keccak(b"Endorsed(uint64,bytes32,uint64,uint64,uint32)"))
    t, target = _event(logs, hx(APP), realized, [topic(epoch), root], ["uint64", "bytes32"])
    _, h, _ = _event(logs, hx(APP), endorsed, [topic(t), hx(target)], ["uint64", "uint64", "uint32"])
    check((t, h) == pair.CASES[epoch][1:3], "different realization or endorsement step")


def _submit(rpc, pins, quote, epoch):
    inclusion = INCLUSION[epoch]
    wire.validate(quote, at=inclusion)
    check(
        rpc("eth_chainId") == hex(31337)
        and pins.sender == SENDER
        and pins.verifier == hx(APP)
        and pins.reward_contract is None,
        "unexpected local transaction",
    )
    params = {
        "to": pins.verifier,
        "from": SENDER,
        "value": "0x0",
        "type": "0x2",
        "gas": hex(quote["gas_limit"]),
        "maxFeePerGas": hex(int(quote["max_fee_per_gas_wei"])),
        "maxPriorityFeePerGas": hex(int(quote["max_priority_fee_per_gas_wei"])),
        "data": quote["calldata"],
    }
    rpc("evm_setAutomine", False)
    try:
        sent = rpc("eth_sendTransaction", params)
        check(costs._mine(rpc, inclusion) == [sent], "wrong inclusion")
    finally:
        rpc("evm_setAutomine", True)
    result = reconcile(rpc, pins, quote, sent)
    charge = costs._charge(rpc, sent)
    check(
        charge["fee_wei"] == int(wire.receipt(quote, result)["gas_cost_wei"]),
        "wrong sender cost",
    )
    expected = quote["target"] if result["success"] else quote["accepted"]
    actual = _view(rpc, hx(APP), hex(result["block_number"]), "latest", STATE)
    check(_state(actual, pins.network) == expected, "wrong delayed head")
    if result["success"]:
        check(actual[3:5] == (epoch, 8 * epoch), "different published epoch")
        _support(
            rpc("eth_getTransactionReceipt", sent)["logs"],
            epoch,
            expected["block_root"],
        )
    return result


def session(incoming, outgoing, *, epoch):
    supplied = _read(incoming, "quote", "record")
    start, _, proof, record, _, _ = fixture(epoch)
    check(supplied == hx(record), "unexpected local record")
    accepted, target = points(start, record, epoch)
    inclusion = INCLUSION[epoch]
    until = expiry(inclusion)
    with chain(timestamp=inclusion - 60) as rpc:
        pins = setup(rpc, start, target, inclusion)
        intent = stock.terms(pins, accepted, target, proof)

        def sample(at, previous=None):
            costs._mine(rpc, at)
            return observe(rpc, pins, intent, at=at, until=until, previous=previous, max_head_age=0)

        original = sample(inclusion - 2)
        deadline = time.monotonic() + (until - original["quoted_at"])
        _write(outgoing, original)
        check(
            _read(incoming, "recheck", "calldata_hash") == original["calldata_hash"],
            "changed proposal",
        )
        check(time.monotonic() < deadline, "expired proposal")
        latest = sample(inclusion - 1, original)
        _write(outgoing, latest)
        supplied = _read(incoming, "submit", "quote")
        check(wire.validate(supplied, at=inclusion) == latest, "wrong decision")
        now = observe(
            rpc,
            pins,
            intent,
            at=inclusion - 1,
            until=until,
            previous=latest,
            max_head_age=0,
        )
        check(now == latest and time.monotonic() < deadline, "stale decision")
        _write(outgoing, _submit(rpc, pins, latest, epoch))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("direct",))
    cli.add_argument("epoch", type=int, choices=tuple(FIXTURES))
    args = cli.parse_args()
    try:
        session(
            sys.stdin.buffer,
            sys.stdout.buffer,
            epoch=args.epoch,
        )
    except EOFError:
        return 0
    except (OSError, ValueError, RuntimeError):
        _write(sys.stdout.buffer, {"error": "rejected"})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
