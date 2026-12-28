"""Check actual Anvil account paths and Solidity mapping leaves in one pinned state."""

import rlp
from eth_hash.auto import keccak
from trie import HexaryTrie
from trie.exceptions import BadTrieProof, InvalidNode, MissingTrieNode

from reader.codec import blob, check

from .common import key, quantity

EMPTY = keccak(rlp.encode(b""))


def lookup(root, path, proof):
    check(0 < len(proof) <= 65, "unexpected trie path length")
    nodes = [blob(n, None, limit=2048) for n in proof]
    if root == EMPTY:
        check(nodes == [b"\x80"], "wrong empty trie witness")
        return b""
    # Reconstruct the exact visited path to reject unrelated or out-of-order nodes.
    db = {keccak(node): node for node in nodes}
    check(root in db, "root node absent from proof")
    tree = HexaryTrie(db, root_hash=root)
    try:
        check(
            [rlp.encode(n) for n in tree.get_proof(path)] == nodes,
            "unexpected proof order",
        )
        return HexaryTrie.get_from_proof(root, path, [rlp.decode(n) for n in nodes])
    except (MissingTrieNode, BadTrieProof, InvalidNode, rlp.DecodingError) as exc:
        raise ValueError("invalid trie proof") from exc


def account(header, expected, proof, code, values):
    addr = blob(expected["address"], 20)
    check(
        proof["address"] == expected["address"]
        and proof["codeHash"] == expected["codeHash"]
        and keccak(blob(code, None, limit=24576)) == blob(expected["codeHash"]),
        "runtime or address",
    )
    leaf = lookup(blob(header["stateRoot"]), keccak(addr), proof["accountProof"])
    root = blob(proof["storageHash"])
    nonce = quantity(proof["nonce"])
    check(
        nonce > 0
        and quantity(proof["balance"]) == 0
        and leaf == rlp.encode([nonce, 0, root, blob(expected["codeHash"])]),
        "different account",
    )
    for item, (id_, expected_value) in zip(proof["storageProof"], values, strict=True):
        slot = key(id_)
        check(item["key"] == slot, "different mapping slot")
        value = lookup(root, keccak(blob(slot)), item["proof"])
        if expected_value is None:
            check(not value and item["value"] == "0x0", "missing absence proof")
        else:
            n = int.from_bytes(blob(expected_value), "big")
            check(
                n > 0 and value == rlp.encode(n) and quantity(item["value"]) == n,
                "different storage value",
            )


def check_states(data, pin):
    mode = pin["mode"]
    for state in ("before", "after", "header", "expired"):
        p = data if state == "header" else data[state]
        check(p["header"] == pin[state], "unexpected external checkpoint")
        count = 2
        if mode != "full":
            if state == "before":
                count = int(mode in ("direct", "published"))
            elif state == "after":
                count = 1
        observations = [
            (row["source"], row["stored"] if i < count else None)
            for i, row in enumerate(data["observations"])
        ]
        record = [(pin["event"], None if state == "before" else pin["payload"])]
        for role, values in (("archive", observations), ("receiver", record)):
            account(p["header"], pin[role], p[role], data["code"][role], values)
