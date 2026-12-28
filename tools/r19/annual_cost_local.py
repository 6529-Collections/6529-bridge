"""Shared local Prague receipt checks. Only use inside daily_cost.chain()."""

import json
import time
from hashlib import sha256

import rlp
from eth_hash.auto import keccak

from reader.codec import check

from .certified_standing import APP, DEPLOYER
from .daily_cost import hx
from .sepolia import raw

# Anvil's first account, creation nonces two and three. Each chain starts from scratch.
THIRD = keccak(rlp.encode([DEPLOYER, 2]))[-20:]
FOURTH = keccak(rlp.encode([DEPLOYER, 3]))[-20:]


def artifact(directory, source, name):
    return json.loads((directory / f"{source}.sol" / f"{name}.json").read_bytes())


def bill(rpc, data, to, *, seat=0, value=0, expected=None, refused=None, created=THIRD):
    """Simulate and measure one local transaction from a builtin development account."""
    check(rpc("eth_chainId") == hex(31337), "expected a local chain")
    check(to in (None, APP, THIRD, FOURTH) and seat in (0, 1, 2), "wrong local endpoint")
    check(to is not None or (seat == 0 and created in (THIRD, FOURTH)), "wrong constructor")
    check(0 <= value <= 10**18 and (not value or to == THIRD), "wrong synthetic funding")
    inputs = raw(data)
    tx = {"data": data, "from": rpc("eth_accounts")[seat], "gas": hex(16_000_000), "value": hex(value)}
    if to:
        tx["to"] = hx(to)
    if refused is None:
        answer = raw(rpc("eth_call", tx, "latest"))
        check(expected is None or expected == answer, "different return value")
    else:
        rpc("eth_call", tx, "latest", expected_error=hx(keccak(refused.encode())[:4]))
        answer = b""
    tx_hash = rpc("eth_sendTransaction", tx)
    for _ in range(50):
        receipt = rpc("eth_getTransactionReceipt", tx_hash)
        if receipt:
            break
        time.sleep(0.1)
    check(
        receipt
        and receipt["status"] == hex(int(refused is None))
        and receipt["transactionHash"] == tx_hash
        and receipt["to"] == tx.get("to")
        and receipt["from"] == tx["from"]
        and receipt["contractAddress"] == (None if to else hx(created)),
        "different local receipt",
    )
    if expected is not None or refused is not None:
        check(not receipt["logs"], "unexpected side effect")
    if to is None:
        check(answer and raw(rpc("eth_getCode", hx(created), "latest")) == answer, "wrong deployed code")
    block = rpc("eth_getBlockByNumber", receipt["blockNumber"], False)
    check(
        block["hash"] == receipt["blockHash"] and block["transactions"] == [tx_hash], "different local block"
    )
    return {
        "gas": int(receipt["gasUsed"], 16),
        "calldata": len(inputs),
        "nonzero": len(inputs) - inputs.count(0),
        "return_bytes": len(answer),
        "call_sha256": sha256(inputs).hexdigest(),
    }
