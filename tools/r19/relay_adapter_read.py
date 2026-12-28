"""Read-only simulation and receipt matching for the relay quote format.

Supply a JSON-RPC method callback and independent contract and network pins.
The provider is an observation source. No consensus key or wallet is used.
These checks do not authenticate Ethereum finality.
"""

from dataclasses import dataclass

from eth_abi import decode, encode
from eth_abi.exceptions import DecodingError
from eth_hash.auto import keccak

from reader.codec import blob, check, uint

from . import relay_adapter as wire

STATE = "(bytes32,bytes32,bytes32,uint64,uint64,uint64,uint64,uint32,bytes32,bytes32,bytes32,uint32)"
ADVANCED = wire.hx(keccak(b"Advanced(bytes32,uint64,bytes32,uint64)"))


@dataclass(frozen=True)
class Pins:
    chain_id: int
    network: str
    verifier: str
    bootstrap: str
    verifier_code_hash: str
    sender: str
    reward_contract: str | None = None
    reward_code_hash: str | None = None
    dependencies: tuple[tuple[str, str], ...] = ()


def _quantity(value):
    check(
        type(value) is str and value.startswith("0x") and 3 <= len(value) <= 66 and hex(int(value, 16)) == value,
        "noncanonical quantity",
    )
    return int(value, 16)


def _result(types, data):
    encoded = blob(data, None, limit=4096)
    try:
        values = decode(types, encoded)
    except DecodingError as error:
        raise ValueError("invalid return data") from error
    check(encoded == encode(types, values), "different ABI result")
    return values


def _state(row, network):
    check(wire.hx(row[0]) == network, "different source network")
    return wire.point(
        {"block_root": wire.hx(row[1]), "state_root": wire.hx(row[2]), "height": row[5], "native_time_ms": row[6]}
    )


def _view(rpc, address, at, name, result, types=(), values=()):
    data = keccak((name + "(" + ",".join(types) + ")").encode())[:4] + encode(types, values)
    answer = rpc("eth_call", {"to": address, "data": wire.hx(data)}, at)
    return _result([result], answer)[0]


def _anchor(rpc, pins, q, at):
    check(_quantity(rpc("eth_chainId")) == uint(pins.chain_id) == q["chain_id"], "wrong chain")
    wire.nonzero(pins.network)
    check(pins.reward_contract is None and pins.reward_code_hash is None, "direct delivery only")
    for field in ("sender", "verifier", "bootstrap", "reward_contract"):
        check(q[field] == getattr(pins, field), "unexpected destination or sender")

    def code(address, digest):
        runtime = blob(rpc("eth_getCode", address, at), None, limit=65536)
        check(keccak(runtime) == wire.nonzero(digest), "different contract code")

    code(pins.verifier, pins.verifier_code_hash)
    for address, digest in pins.dependencies:
        wire.nonzero(address, 20)
        code(address, digest)
    pin = wire.nonzero(pins.bootstrap)
    check(_view(rpc, pins.verifier, at, "bootstrap", "bytes32") == pin, "wrong bootstrap")


def _block(rpc, number, digest):
    header = rpc("eth_getBlockByNumber", hex(number), False)
    check(
        header and _quantity(header["number"]) == number and header["hash"] == digest,
        "observation no longer canonical at provider",
    )
    return header


def observe(rpc, pins, intent, *, at, until, previous=None, max_head_age=None):
    """Simulate at one block with exact sender, payload and gas. Never submit."""
    header = rpc("eth_getBlockByNumber", "latest", False)
    number = _quantity(header["number"])
    tag = hex(number)
    q = wire.quote(
        intent,
        {
            "observed_block": number,
            "observed_hash": header["hash"],
            "quoted_at": uint(at),
            "valid_until": uint(until),
        },
    )
    _anchor(rpc, pins, q, tag)
    if previous is not None:
        wire.recheck(previous, q, at=at)
        _block(rpc, previous["observed_block"], previous["observed_hash"])
    check(_quantity(header["timestamp"]) <= at, "future destination observation")
    if max_head_age is not None:
        check(at - _quantity(header["timestamp"]) <= uint(max_head_age), "stale destination observation")
    check(
        q["gas_limit"] <= _quantity(header["gasLimit"])
        and _quantity(header["baseFeePerGas"]) <= int(q["max_fee_per_gas_wei"]),
        "fee or gas unavailable",
    )
    old = _view(rpc, pins.verifier, tag, "latest", STATE)
    check(_state(old, pins.network) == q["accepted"], "different starting checkpoint")
    tx = {
        "to": pins.verifier,
        "value": "0x0",
        "data": q["calldata"],
        "gas": hex(q["gas_limit"]),
        "maxFeePerGas": hex(int(q["max_fee_per_gas_wei"])),
        "maxPriorityFeePerGas": hex(int(q["max_priority_fee_per_gas_wei"])),
    }
    tx["from"] = pins.sender
    response = rpc("eth_call", tx, tag)
    (updated,) = _result([STATE], response)
    check(_state(updated, pins.network) == q["target"], "different simulated checkpoint")
    _block(rpc, number, q["observed_hash"])
    return q


def _event(logs, address, topic, indexed, types):
    events = [log for log in logs if log["address"] == address and log["topics"][:1] == [topic]]
    check(len(events) == 1, "expected one matching event")
    log = events[0]
    check(log["topics"][1:] == indexed, "different indexed arguments")
    return _result(types, log["data"])


def reconcile(rpc, pins, q, tx_hash):
    """Read an exact inclusion and account for a success or a reverted attempt."""
    wire.validate(q)
    wire.nonzero(tx_hash)
    tx = rpc("eth_getTransactionByHash", tx_hash)
    rec = rpc("eth_getTransactionReceipt", tx_hash)
    check(tx and rec and tx["hash"] == rec["transactionHash"] == tx_hash, "transaction missing")
    height = _quantity(rec["blockNumber"])
    digest = rec["blockHash"]
    index = _quantity(rec["transactionIndex"])
    _anchor(rpc, pins, q, hex(height))
    _block(rpc, q["observed_block"], q["observed_hash"])
    old = _view(rpc, pins.verifier, hex(q["observed_block"]), "latest", STATE)
    check(_state(old, pins.network) == q["accepted"], "different observed checkpoint")
    header = _block(rpc, height, digest)
    check(
        index < len(header["transactions"])
        and header["transactions"][index] == tx_hash
        and all(tx[k] == rec[k] for k in ("blockHash", "blockNumber", "transactionIndex", "from", "to")),
        "transaction does not match block",
    )
    check(
        tx["from"] == pins.sender
        and tx["to"] == (pins.verifier)
        and tx["chainId"] == hex(pins.chain_id)
        and tx["input"] == q["calldata"]
        and tx["value"] == "0x0"
        and tx["type"] == "0x2"
        and tx.get("accessList", []) == [],
        "unexpected transaction",
    )
    cap, tip = int(q["max_fee_per_gas_wei"]), int(q["max_priority_fee_per_gas_wei"])
    price = min(cap, _quantity(header["baseFeePerGas"]) + tip)
    check(
        tx["gas"] == hex(q["gas_limit"])
        and tx["maxFeePerGas"] == hex(cap)
        and tx["maxPriorityFeePerGas"] == hex(tip)
        and rec["effectiveGasPrice"] == hex(price),
        "different fees",
    )
    check(rec["status"] in ("0x0", "0x1"), "missing execution status")
    success = rec["status"] == "0x1"
    logs = rec["logs"]
    check(
        all(
            log["transactionHash"] == tx_hash
            and log["blockHash"] == digest
            and log["blockNumber"] == hex(height)
            and log["transactionIndex"] == hex(index)
            and log.get("removed", False) is False
            for log in logs
        ),
        "receipt logs moved",
    )
    advanced, credited = None, 0
    if success:
        target = q["target"]
        topics = [target["block_root"], wire.hx(target["height"].to_bytes(32, "big"))]
        root, stamp = _event(logs, pins.verifier, ADVANCED, topics, ["bytes32", "uint64"])
        advanced = {
            "height": target["height"],
            "block_root": topics[0],
            "state_root": wire.hx(root),
            "native_time_ms": stamp,
        }
    else:
        check(logs == [], "failed execution with logs")
    report = {
        "version": 1,
        "chain_id": pins.chain_id,
        "sender": pins.sender,
        "calldata_hash": q["calldata_hash"],
        "tx_hash": tx_hash,
        "block_number": height,
        "block_hash": digest,
        "success": success,
        "gas_used": _quantity(rec["gasUsed"]),
        "effective_gas_price_wei": str(price),
        "credited_wei": str(credited),
        "advanced": advanced,
    }
    wire.receipt(q, report)
    return report
