"""Time and account for the fixed clock example on fresh loopback Anvil chains.

Synthetic transactions only. Each call is approved while the quote is valid
and waits in Anvil's pending pool until the chosen block.
This experiment neither authorizes a live relay nor establishes Ethereum finality.
"""

import argparse
import json
from dataclasses import replace

from eth_hash.auto import keccak

from reader.codec import check

from . import clock_operator as op
from . import relay_adapter as wire
from .annual_cost_local import THIRD, bill
from .certified_standing import APP, FEED
from .daily_cost import chain, hx
from .relay_adapter_read import STATE, _state, _view, observe, reconcile
from .sepolia import calldata, raw

START = op.INCLUSION - 2
EXPIRY = START + op.TTL
def _mine(rpc, at):
    rpc("evm_setNextBlockTimestamp", at)
    rpc("evm_mine")
    head = rpc("eth_getBlockByNumber", "latest", False)
    check(int(head["timestamp"], 16) == at, "different inclusion time")
    return head["transactions"]


def _charge(rpc, txid, payout=0):
    """One transaction per sender per block, including the two-sender races."""
    tx = rpc("eth_getTransactionByHash", txid)
    receipt = rpc("eth_getTransactionReceipt", txid)
    block = receipt["blockNumber"]
    sender = tx["from"]
    before = int(rpc("eth_getBalance", sender, hex(int(block, 16) - 1)), 16)
    after = int(rpc("eth_getBalance", sender, block), 16)
    gas = int(receipt["gasUsed"], 16)
    price = int(receipt["effectiveGasPrice"], 16)
    fee = gas * price
    value = int(tx["value"], 16)
    check(
        tx["hash"] == receipt["transactionHash"] == txid
        and tx["blockHash"] == receipt["blockHash"]
        and before - after == fee + value - payout,
        "sender balance does not reconcile",
    )
    return {
        "gas": gas,
        "wei_per_gas": price,
        "fee_wei": fee,
        "deposit_wei": value,
        "payout_wei": payout,
        "bytes": len(raw(tx["input"])),
    }


def _setup_cost(rpc):
    steps = ("openings", "verifier")
    targets = (hx(FEED), hx(APP))
    amounts = (0, 0)
    check(int(rpc("eth_blockNumber"), 16) == len(steps), "unexpected setup blocks")
    costs = {}
    for i, name in enumerate(steps):
        (txid,) = rpc("eth_getBlockByNumber", hex(i + 1), False)["transactions"]
        receipt = rpc("eth_getTransactionReceipt", txid)
        cost = _charge(rpc, txid)
        check(
            receipt["status"] == "0x1"
            and (receipt["contractAddress"] or receipt["to"]) == targets[i]
            and cost["deposit_wei"] == amounts[i],
            "different setup transaction",
        )
        costs[name] = cost
    return costs


def _offer(rpc, pins, intent, previous=None):
    at = START if previous is None else START + 1
    return observe(rpc, pins, intent, at=at, until=EXPIRY, previous=previous, max_head_age=0)


def _enqueue(rpc, quote):
    # Restrict the child to test accounts, the fixed verifier and
    # calls assembled here. No signing API or caller-provided transaction.
    wire.validate(quote, at=START + 1)
    dest = quote["reward_contract"] or quote["verifier"]
    accounts = rpc("eth_accounts")
    check(
        rpc("eth_chainId") == hex(31337)
        and accounts[1] == op.SENDER
        and quote["sender"] in (accounts[1], accounts[3])
        and dest == hx(APP),
        "unexpected local transaction",
    )
    tx = {
        "to": dest,
        "from": quote["sender"],
        "value": "0x0",
        "type": "0x2",
        "data": quote["calldata"],
        "gas": hex(quote["gas_limit"]),
        "maxFeePerGas": hex(int(quote["max_fee_per_gas_wei"])),
        "maxPriorityFeePerGas": hex(int(quote["max_priority_fee_per_gas_wei"])),
    }
    txid = rpc("eth_sendTransaction", tx)
    pending = rpc("eth_getTransactionByHash", txid)
    check(
        pending
        and pending["blockNumber"] is None
        and pending["input"] == tx["data"]
        and rpc("eth_getTransactionReceipt", txid) is None,
        "expected pending approval",
    )
    return txid


def _quote_open(quote, at):
    try:
        wire.validate(quote, at=at)
    except ValueError:
        if at < quote["valid_until"]:
            raise
        return False
    return True


def _attempt(rpc, pins, quote, txid):
    result = reconcile(rpc, pins, quote, txid)
    charge = _charge(rpc, txid)
    info = wire.receipt(quote, result)
    check(int(info["gas_cost_wei"]) == charge["fee_wei"], "different execution charge")
    check(result["credited_wei"] == "0", "unexpected payment")
    return {
        **charge,
        "calldata_hash": quote["calldata_hash"],
        "success": result["success"],
        "credited_wei": int(result["credited_wei"]),
        "net_wei": int(info["net_wei"]),
        "operating_cost_wei": int(quote["operating_cost_wei"]),
    }


def _case(kind, delay, *, rival=False):
    start, anchor, proof, record, _, _ = op.fixture()
    old, new = op.points(start, record)
    with chain(timestamp=op.INCLUSION - 60) as rpc:
        pins = op.setup(rpc, start, anchor, new)
        accounts = rpc("eth_accounts")[:4]
        setup = _setup_cost(rpc)
        first = pins
        intent = op.terms(first, old, new, proof)
        routes = [(first, intent)]
        if rival:
            other = replace(pins, sender=accounts[3])
            routes.append((other, op.terms(other, old, new, proof)))

        _mine(rpc, START)
        quotes = [_offer(rpc, p, i) for p, i in routes]
        _mine(rpc, START + 1)
        approvals = [_offer(rpc, p, i, q) for (p, i), q in zip(routes, quotes, strict=True)]
        at = op.INCLUSION + delay
        rpc("evm_setAutomine", False)
        try:
            hashes = [_enqueue(rpc, q) for q in approvals]
            order = _mine(rpc, at)
            check(order == hashes, "unexpected transaction order")
        finally:
            rpc("evm_setAutomine", True)
        charged = [_attempt(rpc, p, q, h) for (p, _), q, h in zip(routes, approvals, hashes, strict=True)]
        won = charged[0]["success"]
        current = _state(_view(rpc, hx(APP), "latest", "latest", STATE), pins.network)
        check(current == (new if won else old), "wrong checkpoint after inclusion")
        if rival:
            check(
                won and not charged[1]["success"] and not charged[1]["credited_wei"], "two competing advances"
            )
        return {
            "setup": setup,
            "inclusion_delay_s": delay,
            "state_age_s": at - new["native_time_ms"] // 1000,
            "approved_at": approvals[0]["quoted_at"],
            "final_height": current["height"],
            "quote_open": _quote_open(approvals[0], at),
            "first": charged[0],
            "competitor": charged[1] if rival else None,
        }


def measure():
    """Compare independent local histories. Each row starts a fresh test chain."""
    cases = {"direct": _case("direct", 0), "direct_late": _case("direct", 121)}
    cases["direct_race"] = _case("direct", 0, rival=True)
    direct = cases["direct"]["setup"]
    for name, row in cases.items():
        check(row.pop("setup") == direct, "setup changed")
    return {
        "inclusion": op.INCLUSION,
        "quote_expiry": EXPIRY,
        "direct_setup": direct,
        "cases": cases,
    }


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(json.dumps(measure(), indent=2))
