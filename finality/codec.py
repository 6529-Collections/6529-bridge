"""Canonical bytes, tagged commitments and native BLS verification."""

from eth_hash.auto import keccak
from pyblst import BlstP1Element as P1, BlstP2Element as P2, final_verify, miller_loop

from ethproof.beacon import DST, G1  # Same standardized BLS variant and generator.

ZERO = bytes(32)
NETWORK = bytes([7]) * 32
START = 1_794_441_600_000
HOUR = 3_600_000
DAY = 24 * HOUR


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def raw(s, size=32):
    check(isinstance(s, str) and s.startswith("0x"), "hex prefix")
    b = bytes.fromhex(s[2:])
    check(s == hx(b) and (size is None or size == len(b)), "hex encoding")
    return b


def hx(b):
    return "0x" + b.hex()


def word(n):
    return n.to_bytes(32, "big")


def number(b):
    return int.from_bytes(b, "big")


def h(tag, *args):
    return keccak(keccak(("6529." + tag).encode()) +
                  b"".join(word(v) if isinstance(v, int) else v for v in args))


def top(rows, combine):
    while len(rows) > 1:
        rows = [combine(rows[i], rows[i + 1]) if i + 1 < len(rows) else rows[i]
                for i in range(0, len(rows), 2)]
    return rows[0]


def root(tag, rows):
    return h(tag, len(rows), top(rows, lambda a, b: h("MerkleNode.v1", a, b)) if rows else ZERO)


def verify(signers, msg, signature):
    key = P1()
    for entry in signers:
        point = P1.uncompress(raw(entry["pubkey"], 48))
        check(point != P1(), "empty key")
        key = key + point
    sig = P2.uncompress(signature)
    check(key != P1() and sig != P2() and
          final_verify(miller_loop(key, P2.hash_to_group(msg, DST)), miller_loop(G1, sig)),
          "BLS signature")
