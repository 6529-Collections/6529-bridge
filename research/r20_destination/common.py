"""Prague header fields and Solidity bytes32 mapping keys."""

import rlp
from eth_hash.auto import keccak

from finality.codec import hx
from reader.codec import blob, check

# Ethereum execution header order through EIP-7685. None means a quantity.
FIELDS = (
    ("parentHash", 32),
    ("sha3Uncles", 32),
    ("miner", 20),
    ("stateRoot", 32),
    ("transactionsRoot", 32),
    ("receiptsRoot", 32),
    ("logsBloom", 256),
    ("difficulty", None),
    ("number", None),
    ("gasLimit", None),
    ("gasUsed", None),
    ("timestamp", None),
    ("extraData", 0),
    ("mixHash", 32),
    ("nonce", 8),
    ("baseFeePerGas", None),
    ("withdrawalsRoot", 32),
    ("blobGasUsed", None),
    ("excessBlobGas", None),
    ("parentBeaconBlockRoot", 32),
    ("requestsHash", 32),
)


def quantity(value):
    n = int(value, 16)
    check(0 <= n < 2**256 and value == hex(n), "invalid RPC quantity")
    return n


def header(block):
    return {k: block[k] for k in ("number", "hash", "timestamp", "stateRoot")}


def wire(block):
    result = rlp.encode(
        [
            quantity(block[k]) if size is None else blob(block[k], size)
            for k, size in FIELDS
        ]
    )
    check(keccak(result) == blob(block["hash"]), "header hash mismatch")
    return hx(result)


def key(value):
    return hx(keccak(blob(value) + bytes(32)))
