"""Build, recheck and cost a relay proposal offline. Never signs or sends.

A wire check does not establish finality, a live offer or transaction inclusion.
Use relay_adapter_read with independent pins and a read-only node for simulation.
"""

import argparse
import json
import re
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import array, blob, check, fields, parse, uint

COMMON = "version chain_id verifier bootstrap sender reward_contract accepted target"
TERMS = "gas_limit max_fee_per_gas_wei max_priority_fee_per_gas_wei operating_cost_wei min_reward_wei"
OBSERVATION = "observed_block observed_hash quoted_at valid_until"
QUOTE = f"{COMMON} {OBSERVATION} {TERMS} calldata_hash calldata"
ECHO = "version chain_id sender calldata_hash"
RECEIPT = f"{ECHO} tx_hash block_number block_hash success gas_used effective_gas_price_wei credited_wei advanced"

MAX_BYTES = 1 << 20
DIRECT = keccak(b"advance(bytes)")[:4]


def hx(raw):
    return "0x" + raw.hex()


def nonzero(value, size=32):
    raw = blob(value, size)
    check(any(raw), "zero identifier")
    return raw


def decimal(value, bits=128):
    check(type(value) is str and len(value) <= 78 and re.fullmatch(r"0|[1-9][0-9]*", value), "noncanonical decimal")
    return uint(int(value), bits)


def point(row):
    fields(row, "height block_root state_root native_time_ms")
    uint(row["height"])
    uint(row["native_time_ms"])
    nonzero(row["block_root"])
    nonzero(row["state_root"])
    return row


def _wire(evidence, ids, minimum, paid):
    body = blob(evidence, None, limit=MAX_BYTES)
    check(not paid and ids == [] and decimal(minimum) == 0, "direct delivery only")
    data = DIRECT + encode(["bytes"], [body])
    check(len(data) <= MAX_BYTES, "oversized relay calldata")
    return data


def unpack(q):
    """Bound evidence length before decoding. Re-encode the complete call."""
    data = blob(q["calldata"], None, limit=MAX_BYTES)
    check(keccak(data) == nonzero(q["calldata_hash"]), "different calldata hash")
    paid = q["reward_contract"] is not None
    head = 32
    args = data[4:]

    def word(offset):
        check(offset + 32 <= len(args), "short ABI word")
        return int.from_bytes(args[offset : offset + 32], "big")

    count = word(head)
    start = head + 32
    check(0 < count <= len(args) - start, "missing evidence")
    evidence = hx(args[start : start + count])
    ids = []
    check(data == _wire(evidence, ids, q["min_reward_wei"], paid), "different selector, arguments or padding")
    return evidence, ids


def validate(q, *, at=None):
    fields(q, QUOTE)
    check(uint(q["version"]) == 1 and uint(q["chain_id"]) > 0, "unknown version or chain")
    nonzero(q["bootstrap"])
    nonzero(q["observed_hash"])
    addresses = [nonzero(q[k], 20) for k in ("sender", "verifier")]
    check(q["reward_contract"] is None, "direct delivery only")
    check(len(set(addresses)) == len(addresses), "expected distinct addresses")
    old, new = point(q["accepted"]), point(q["target"])
    check(
        new["height"] > old["height"]
        and new["native_time_ms"] > old["native_time_ms"]
        and new["block_root"] != old["block_root"],
        "no advance",
    )
    uint(q["observed_block"])
    start, end = uint(q["quoted_at"]), uint(q["valid_until"])
    check(start < end, "empty quote window")
    if at is not None:
        check(start <= uint(at) < end, "quote outside its validity window")
    limit = uint(q["gas_limit"])
    cap = decimal(q["max_fee_per_gas_wei"])
    check(limit > 0 and cap > 0 and decimal(q["max_priority_fee_per_gas_wei"]) <= cap, "invalid fee limits")
    uint(limit * cap + decimal(q["operating_cost_wei"]), 128)
    unpack(q)
    return q


def quote(intent, observation):
    """Encode exact calldata from supplied facts. Neither input is a trust anchor."""
    fields(intent, f"{COMMON} {TERMS} evidence bounty_ids")
    fields(observation, OBSERVATION)
    args = dict(intent)
    data = _wire(
        args.pop("evidence"), args.pop("bounty_ids"), args["min_reward_wei"], args["reward_contract"] is not None
    )
    return validate(dict(**args, **observation, calldata_hash=hx(keccak(data)), calldata=hx(data)))


def summary(q, *, at):
    validate(q, at=at)
    reserve = q["gas_limit"] * decimal(q["max_fee_per_gas_wei"]) + decimal(q["operating_cost_wei"])
    return {
        "to": q["reward_contract"] or q["verifier"],
        "value_wei": "0",
        "calldata_hash": q["calldata_hash"],
        "reserve_wei": str(reserve),
        "net_at_floor_wei": str(decimal(q["min_reward_wei"]) - reserve),
    }


def recheck(original, fresh, *, at):
    validate(original, at=at)
    result = summary(fresh, at=at)
    check(
        all(original[k] == fresh[k] for k in set(original) - set(OBSERVATION.split())),
        "changed quote requires a new decision",
    )
    check(
        original["quoted_at"] <= fresh["quoted_at"] and fresh["valid_until"] == original["valid_until"],
        "older observation or changed expiry",
    )
    check(
        original["observed_block"] <= fresh["observed_block"]
        and (
            (original["observed_block"] == fresh["observed_block"])
            == (original["observed_hash"] == fresh["observed_hash"])
        ),
        "conflicting observation",
    )
    return result


def receipt(q, result):
    """Check a report and cost this attempt. No chain canonicality is implied."""
    validate(q)
    fields(result, RECEIPT)
    check(
        uint(result["version"]) == 1
        and uint(result["chain_id"]) == q["chain_id"]
        and all(q[k] == result[k] for k in ECHO.split()),
        "different transaction context",
    )
    nonzero(result["tx_hash"])
    nonzero(result["block_hash"])
    check(
        uint(result["block_number"]) > q["observed_block"] and result["block_hash"] != q["observed_hash"],
        "old receipt",
    )
    gas, price = uint(result["gas_used"]), decimal(result["effective_gas_price_wei"])
    check(0 < gas <= q["gas_limit"] and price <= decimal(q["max_fee_per_gas_wei"]), "receipt exceeds reservation")
    credited = decimal(result["credited_wei"])
    check(type(result["success"]) is bool, "missing execution status")
    if result["success"]:
        check(point(result["advanced"]) == q["target"], "different advancement")
        check(credited == 0, "unexpected payment")
    else:
        check(result["advanced"] is None and credited == 0, "revert cannot advance or pay")
    cost = gas * price + decimal(q["operating_cost_wei"])
    return {
        "success": result["success"],
        "gas_cost_wei": str(gas * price),
        "cost_wei": str(cost),
        "net_wei": str(credited - cost),
    }


def read(path):
    with Path(path).open("rb") as handle:
        return parse(handle.read(5_000_001))


def example():
    """Small transport vectors. The opaque test bytes are not a finality proof."""
    old = {
        "height": 24,
        "block_root": "0x" + "ab" * 32,
        "state_root": "0x" + "cd" * 32,
        "native_time_ms": 1792461600000,
    }
    new = {
        "height": 311,
        "block_root": "0x" + "ef" * 32,
        "state_root": "0x" + "ac" * 32,
        "native_time_ms": 1792548000000,
    }
    intent = {
        "version": 1,
        "chain_id": 31337,
        "verifier": "0x" + "11" * 20,
        "bootstrap": "0x" + "aa" * 32,
        "sender": "0x" + "22" * 20,
        "reward_contract": None,
        "accepted": old,
        "target": new,
        "gas_limit": 300_000,
        "max_fee_per_gas_wei": "5000000000",
        "max_priority_fee_per_gas_wei": "1000000000",
        "operating_cost_wei": "100000000000000",
        "min_reward_wei": "0",
        "evidence": hx(b"test:transport"),
        "bounty_ids": [],
    }
    obs = {
        "observed_block": 42,
        "observed_hash": "0x" + "44" * 32,
        "quoted_at": 1792552801,
        "valid_until": 1792552861,
    }
    q = quote(intent, obs)
    fresh = quote(intent, dict(obs, observed_block=43, observed_hash="0x" + "55" * 32, quoted_at=1792552813))
    report = {
        "version": 1,
        "chain_id": 31337,
        "sender": q["sender"],
        "calldata_hash": q["calldata_hash"],
        "tx_hash": "0x" + "66" * 32,
        "block_number": 44,
        "block_hash": "0x" + "88" * 32,
        "success": True,
        "gas_used": 260_000,
        "effective_gas_price_wei": "2000000000",
        "credited_wei": q["min_reward_wei"],
        "advanced": new,
    }
    return {"intent": intent, "observation": obs, "quote": q, "recheck": fresh, "receipt": report}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="cmd")
    demo = commands.add_parser("example")
    demo.add_argument("kind", choices=("direct",))
    demo.add_argument("part", choices=("intent", "observation", "quote", "recheck", "receipt"))
    for name, inputs in (
        ("quote", ("intent", "observation")),
        ("check", ("original",)),
        ("recheck", ("original", "fresh")),
        ("receipt", ("original", "result")),
    ):
        cmd = commands.add_parser(name)
        for key in inputs:
            cmd.add_argument(key, type=Path)
        if name in ("check", "recheck"):
            cmd.add_argument("--at", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "example":
            result = example()[args.part]
        elif args.cmd == "quote":
            result = quote(read(args.intent), read(args.observation))
        elif args.cmd == "check":
            result = summary(read(args.original), at=args.at)
        elif args.cmd == "recheck":
            result = recheck(read(args.original), read(args.fresh), at=args.at)
        else:
            result = receipt(read(args.original), read(args.result))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
