"""Offline ABI layout for the staged Trial 05 relay. No transaction submission."""

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, uint
from tools.r19 import native_relay
from tools.r19.shs_frames import PRIOR

from .codec import mask

FRAME = f"({native_relay.STATE},uint32,bytes32,bytes,bytes,uint32[],bytes32[],bytes)"
META = f"({PRIOR},{PRIOR},bytes32,bytes[4],bytes[],bytes32[])"
LINK = f"{META[:-1]},{FRAME}[])"
VOTES = ("bytes32", "uint32", "uint32[]", "bytes32[]", "bytes[]")
METHODS = {"begin": (META,), "openFrame": ("bytes32", FRAME), "votes": VOTES}
LIMIT = 125_000


def selector(method):
    return keccak((method + "(" + ",".join(METHODS[method]) + ")").encode("ascii"))[:4]


def call(method, values):
    raw = selector(method) + encode(METHODS[method], values)
    check(len(raw) <= LIMIT, "oversize relay input")
    return raw


def readback(method, raw):
    """Check the selector and canonical ABI. Content is separately bound by package()."""
    check(
        4 <= len(raw) <= LIMIT and raw[:4] == selector(method), "different relay input"
    )
    values = decode(METHODS[method], raw[4:])
    check(call(method, values) == raw, "noncanonical relay input")
    return values


def batches(head, indices, hashes, signatures, size=42, *, seats=1000):
    """Repeat all ordered identifiers and hashes in each independent signature slice."""
    mask(indices, seats)
    cohort = seats // 8
    # Three array lengths, five ABI head words, two full lists, 73 words per signature.
    maximum = min(48, (LIMIT - 260 - 64 * cohort) // 2336)
    check(0 < uint(size, 32) <= maximum, "wrong signature page size")
    check(
        0 < len(indices) == len(hashes) == len(signatures) <= cohort, "signature count"
    )
    for digest, sig in zip(hashes, signatures, strict=True):
        check(len(sig) == 2264 and keccak(sig) == digest, "different vote signature")
    return [
        (head, start, indices, hashes, signatures[start : start + size])
        for start in range(0, len(indices), size)
    ]


def payloads(data, size=42, *, seats=1000):
    """Yield (method, slot, encoded calldata) in native order for a 264 -> 296 update."""
    roots = data["roots"]
    yield "begin", 311, call("begin", [data["meta"]])
    for slot, frame in zip(range(312, 321), data["frames"], strict=True):
        check(frame[0][2] == slot, "wrong frame height")
        yield "openFrame", slot, call("openFrame", [roots[slot - 1], frame])
        for page in batches(
            roots[slot], frame[5], frame[6], data["votes"][slot], size, seats=seats
        ):
            yield "votes", slot, call("votes", page)
