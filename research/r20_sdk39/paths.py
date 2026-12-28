"""Check account and mapping paths at one independently selected synthetic header."""

import rlp
from eth_hash.auto import keccak

from reader.codec import check, u
from research.r20_action39 import evidence as ev
from research.r20_action39.proofs import PUBLISHED, ROOTS
from research.r20_destination.storage import lookup
from research.r20_reuse import outbound as src
from tools.r19.shs_cost import hx, raw

SLOTS = (*range(1, 24), *range(27, 46))
MODULES = "efa4865b8442127f7be8c3e0c43aaf019c7a98b12345cf3f41904fd409aa365b"
LOCATORS = "4ca83ebf245254b7ffcd37c1f7944a54ecd51718e08389cdd669e6c83836d1a4"


def keys():
    return [*map(ev.key, ROOTS.values()), *[hx(u(i, 32)) for i in SLOTS]]


def snapshot(rpc, contracts, helpers, guarded):
    block = rpc("eth_getBlockByNumber", "latest", False)

    def proof(address, slots):
        return rpc("eth_getProof", address, slots, block["number"])

    return {
        "header": ev.header(block),
        "headerRlp": ev.wire(block),
        "archive": proof(contracts["archive"]["address"], keys()),
        "receiver": proof(contracts["receiver"]["address"], [ev.key(hx(src.EVENT))]),
        "forwarder": proof(contracts["forwarder"]["address"], []) if guarded else None,
        "modules": [proof(v, []) for v in helpers],
    }


def words(item, schedule):
    s = item.observation[0]
    packed = u(s[6], 8) + u(s[5], 8) + u(s[4], 8) + u(s[3], 8)
    cursor = [*s[:3], packed, u(s[7], 32), *s[8:11], u(s[11], 32)]
    return [
        u(item.slot, 32),
        src.PIN,
        src.NETWORK_ID,
        *schedule,
        *cursor,
        *cursor,
        u(item.slot + 23, 32),
    ]


def verified(p, contracts, schedule, item, used):
    """The test harness alone uses this private callback transcript. It is never a trust anchor."""
    header = p["header"]
    h = raw(p["headerRlp"])
    parts = rlp.decode(h)
    root = raw(header["stateRoot"])
    check(
        len(parts) == 21
        and keccak(h) == raw(header["hash"])
        and root == parts[3]
        and int.from_bytes(parts[8]) == ev.quantity(header["number"])
        and int.from_bytes(parts[11]) == ev.quantity(header["timestamp"]),
        "Prague header",
    )
    replies = []

    def read(trie, key, nodes):
        value = lookup(trie, key, nodes)
        replies.append(
            {
                "request": {"root": hx(trie), "keyHash": hx(key), "nodes": nodes},
                "value": hx(value) if value else None,
            }
        )
        return value

    def verify(row, pin, slots, expected, nonce=1):
        check(
            row["address"] == pin["address"]
            and row["codeHash"] == pin["codeHash"]
            and ev.quantity(row["nonce"]) == nonce
            and row["balance"] == "0x0",
            "account binding",
        )
        value = read(root, keccak(raw(pin["address"])), row["accountProof"])
        storage = raw(row["storageHash"])
        check(
            value == rlp.encode([nonce, 0, storage, raw(pin["codeHash"])]),
            "account path",
        )
        for proof, slot, wanted in zip(
            row["storageProof"], slots, expected, strict=True
        ):
            check(int(proof["key"], 16) == int(slot, 16), "storage key")
            found = read(storage, keccak(raw(slot)), proof["proof"])
            n = int.from_bytes(wanted)
            check(
                found == (rlp.encode(n) if n else b"")
                and ev.quantity(proof["value"]) == n,
                "storage value",
            )

    v = [raw(PUBLISHED[5776]), raw(PUBLISHED[5800]) if item.slot == 5800 else b""]
    verify(
        p["archive"], contracts["archive"], keys(), v + words(item, schedule), nonce=3
    )
    verify(
        p["receiver"],
        contracts["receiver"],
        [ev.key(hx(src.EVENT))],
        [bytes([1]) * 32 if used else b""],
    )
    if p["forwarder"] is not None:
        verify(p["forwarder"], contracts["forwarder"], [], [])
    helpers = p["modules"]
    check(
        len(helpers) == 13
        and keccak(b"".join(raw(m["codeHash"]) for m in helpers)).hex() == MODULES
        and keccak(
            b"".join(raw(m["address"]) + raw(m["codeHash"]) for m in helpers)
        ).hex()
        == LOCATORS,
        "module bindings",
    )
    for row in helpers:
        verify(row, row, [], [])
    return replies
