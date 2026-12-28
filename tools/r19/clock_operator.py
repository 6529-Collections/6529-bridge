"""One fixed, offline V1 exchange for a 30-second native schedule.

Only the operator can choose the earlier record. The operator checks local
continuity to the next finalized record before committing to a quote. This
adapter can spend only Anvil's built-in test balance on a fresh local chain.
No endpoint, account, signature, clock, target or file override is accepted.
"""

import argparse
from hashlib import sha256
import sys
import time

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from . import clock_pair as pair
from . import native_relay as native
from . import relay_adapter as wire
from .annual_cost_local import THIRD, artifact, bill
from .certified_standing import APP, FEED
from .daily_cost import chain, hx, send
from .relay_adapter_callback import SENDER, TTL, _read, _write
from .relay_adapter_local import _point
from .relay_adapter_read import Pins, STATE, _state, _view, observe, reconcile
from .sepolia import ROOT, calldata, raw

ARTIFACTS = ROOT / "work/operator-clock-out"
CREATION = {
    "ClockOpenings": "f34a1e67e1c01681e8b351ec49f0a6a37cc4d5a360266501014837e7e8bc8cc9",
    "ClockLink": "3d384d23f2c40c86c5dc2b7fb3ca6c4d395fc958b5c59ecbf08f51a1ff08de21",
}
FIXTURE_SHA = "5103d2474d8a07cc3099037fa68cbd29172f3da6cbd2ffc0963a96966ccbb61e"
INCLUSION = pair.TERMINAL + 60


def fixture():
    data = pair.FIXTURE.read_bytes()
    check(sha256(data).hexdigest() == FIXTURE_SHA, "different operator example")
    return pair.parse(data)


def build(name):
    source = "ClockLink" if name == "ClockOpenings" else name
    obj = artifact(ARTIFACTS, source, name)
    check(sha256(raw(obj["bytecode"]["object"])).hexdigest() == CREATION[name], "wrong clock build")
    return obj


def points(start, record):
    network = start[-1][0]
    found = pair.local(record, network, pair.EPOCH)
    state = keccak(encode(["bytes32", native.STATE], [keccak(b"6529.State.v2"), start[-1]]))
    accepted = _point(start[2], state, 0, pair.T0 * 1000)
    target = _point(found.root, keccak(record[-576:]), found.height, found.native_ms)
    return accepted, target


def setup(rpc, start, anchor, target):
    def code(address):
        return hx(keccak(raw(rpc("eth_getCode", address, "latest"))))

    check(rpc("eth_chainId") == hex(31337) and rpc("eth_accounts")[1] == SENDER, "wrong test chain")
    send(rpc, "helper", build("ClockOpenings")["bytecode"]["object"], FEED)
    check(code(hx(FEED)) == hx(pair.HELPER), "wrong opening verifier")
    send(rpc, "verifier", calldata(build("ClockLink"), "constructor", pair.BOOTSTRAP, start, anchor, FEED), APP)
    native_check = _view(rpc, hx(APP), "latest", "verifier", "address")
    check(_view(rpc, hx(APP), "latest", "openings", "address") == hx(FEED), "wrong dependency")
    return Pins(31337, hx(start[-1][0]), hx(APP), hx(pair.BOOTSTRAP), code(hx(APP)), SENDER,
                None, None,
                tuple((a, code(a)) for a in (native_check, hx(FEED))))


def terms(pins, accepted, target, proof):
    return dict(version=1, chain_id=31337, verifier=pins.verifier, bootstrap=pins.bootstrap,
                sender=pins.sender, reward_contract=pins.reward_contract, accepted=accepted, target=target,
                gas_limit=16_000_000, max_fee_per_gas_wei="3000000000",
                max_priority_fee_per_gas_wei="1000000000", operating_cost_wei="100000000000000",
                min_reward_wei="0", evidence=hx(proof), bounty_ids=[])


def submit_local(rpc, pins, quote):
    check(rpc("eth_chainId") == hex(31337) and pins.sender == SENDER and pins.verifier == hx(APP)
          and pins.reward_contract is None, "unexpected test destination")
    params = {"to": pins.verifier, "from": SENDER, "value": "0x0", "type": "0x2",
              "gas": hex(quote["gas_limit"]), "maxFeePerGas": hex(int(quote["max_fee_per_gas_wei"])),
              "maxPriorityFeePerGas": hex(int(quote["max_priority_fee_per_gas_wei"])), "data": quote["calldata"]}
    before = int(rpc("eth_getBalance", SENDER, "latest"), 16)
    rpc("evm_setNextBlockTimestamp", INCLUSION)
    sent = rpc("eth_sendTransaction", params)
    for _ in range(50):
        if rpc("eth_getTransactionReceipt", sent):
            result = reconcile(rpc, pins, quote, sent)
            block = hex(result["block_number"])
            gas = before - int(rpc("eth_getBalance", SENDER, block), 16)
            check(gas == int(wire.receipt(quote, result)["gas_cost_wei"]), "wrong cost")
            actual = _view(rpc, pins.verifier, block, "latest", STATE)
            expected = quote["target"] if result["success"] else quote["accepted"]
            check(_state(actual, pins.network) == expected, "different result")
            return result
        time.sleep(0.05)
    raise ValueError("missing receipt")


def session(incoming, outgoing):
    supplied = _read(incoming, "quote", "record")
    start, anchor, proof, record, _, _ = fixture()
    check(supplied == hx(record), "unexpected local record")
    accepted, target = points(start, record)
    with chain(timestamp=INCLUSION - 60) as rpc:
        pins = setup(rpc, start, anchor, target)
        intent = terms(pins, accepted, target, proof)
        expiry = INCLUSION - 2 + TTL

        def sample(at, previous=None):
            rpc("evm_setNextBlockTimestamp", at)
            rpc("evm_mine")
            return observe(rpc, pins, intent, at=at, until=expiry, previous=previous, max_head_age=0)

        original = sample(INCLUSION - 2)
        deadline = time.monotonic() + TTL
        _write(outgoing, original)
        check(_read(incoming, "recheck", "calldata_hash") == original["calldata_hash"], "changed proposal")
        check(time.monotonic() < deadline, "expired proposal")
        latest = sample(INCLUSION - 1, original)
        _write(outgoing, latest)
        supplied = _read(incoming, "submit", "quote")
        check(wire.validate(supplied, at=INCLUSION) == latest, "wrong operator decision")
        now = observe(rpc, pins, intent, at=INCLUSION - 1, until=expiry, previous=latest, max_head_age=0)
        check(now == latest and time.monotonic() < deadline, "stale decision")
        _write(outgoing, submit_local(rpc, pins, latest))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("direct",))
    args = cli.parse_args()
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
