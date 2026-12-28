"""Optional comparison with one offline Validator storage read at block 12,397,772."""

import json

from eth_hash.auto import keccak

from ethproof import sepolia
from ethproof import sepolia_rotation as rotation
from ethproof import sepolia_status as status
from ethproof.sepolia_cli import hx, text
from ethproof.sepolia_receipts import _nodes
from ethproof.sepolia_storage import inclusion
from reader.codec import check, num, parse, word

SLOTS = range(22, 31)
LIMIT = 16 * 1024


def _expected(result):
    head = result.head
    return {
        "format": "verified-sepolia-storage-v1",
        "chainId": 11155111,
        "checkpoint": hx(rotation.START_ROOT),
        "checkpointSlot": rotation.START_SLOT,
        "asOfSlot": status.AS_OF_SLOT,
        "finalizedSlot": head.slot,
        "finalizedRoot": hx(head.root),
        "participants": result.participants,
        "blockNumber": head.block_number,
        "blockHash": hx(head.block_hash),
        "timestamp": head.timestamp,
        "stateRoot": hx(head.state_root),
        "contract": hx(status.SOURCE),
        "codeHash": hx(status.SOURCE_CODE),
        "storage": [
            {"key": hx(word(k)), "value": hx(value), "present": True}
            for k, value in zip(SLOTS, result.source_words, strict=True)
        ],
    }


def compare(result, report):
    check(type(report) is bytes and 0 < len(report) <= LIMIT, "Validator report size")
    # Canonical JSON equality also distinguishes 1 from true and 1.0.
    actual = json.dumps(parse(report), sort_keys=True, allow_nan=False)
    check(
        actual == json.dumps(_expected(result), sort_keys=True),
        "different Validator storage report",
    )


def proof(result):
    """Repack this account's existing evidence for chain sepolia-storage."""
    initial = rotation._load()
    updates = initial["updates"] + [sepolia._load()["finality_update"]]
    final, headers, paths = status._load()
    check(keccak(headers[0]) == result.head.block_hash, "different execution header")
    nodes = _nodes(paths[12])
    nonce, balance, root, code = inclusion(result.head.state_root, status.SOURCE, nodes)
    check(code == status.SOURCE_CODE, "different verifier runtime")
    slots = [
        {"key": hx(word(k)), "value": hex(num(value)), "proof": _nodes(path)}
        for k, value, path in zip(SLOTS, result.source_words, paths[13:22], strict=True)
    ]
    account = {
        "address": hx(status.SOURCE),
        "codeHash": hx(code),
        "storageHash": hx(root),
        "accountProof": nodes,
        "nonce": hex(num(nonce)),
        "balance": hex(num(balance)),
        "storageProof": slots,
    }
    data = {
        "format": "sepolia-storage-v1",
        "header": hx(headers[0]),
        "bootstrap": text(initial["bootstrap"]),
        "updates": list(map(text, updates)),
        "finality": text(final),
        "account": account,
    }
    return text(data).encode("ascii")


def arguments(path):
    keys = [arg for slot in SLOTS for arg in ("--key", hx(word(slot)))]
    return [
        "chain",
        "sepolia-storage",
        "--proof",
        str(path),
        "--checkpoint",
        hx(rotation.START_ROOT),
        "--slot",
        str(rotation.START_SLOT),
        "--as-of",
        str(status.AS_OF_SLOT),
        "--block",
        hx(status.HEAD),
        "--contract",
        hx(status.SOURCE),
        "--code-hash",
        hx(status.SOURCE_CODE),
        *keys,
        "--json",
    ]
