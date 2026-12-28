"""Compact 32-vote transport. No change to the signed SHV2 frame."""

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.thousand_input.codec import mask
from research.thousand_input.wire import FRAME, META, LIMIT

WIDTH = 32
STRIDE = 2 + 2264
VOTES = ("bytes32", "uint32", "bytes32[]", "bytes")
METHODS = {"begin": (META,), "openFrame": ("bytes32", FRAME), "votes": VOTES}


def selector(method):
    return keccak((method + "(" + ",".join(METHODS[method]) + ")").encode("ascii"))[:4]


def call(method, params):
    raw = selector(method) + encode(METHODS[method], params)
    check(len(raw) <= LIMIT, "oversize input")
    return raw


def readback(method, wire):
    check(4 <= len(wire) <= LIMIT and wire[:4] == selector(method), "wrong selector or length")
    result = decode(METHODS[method], wire[4:])
    check(call(method, result) == wire, "noncanonical encoding")
    return result


def digests(indices, hashes):
    n = len(indices)
    check(n == len(hashes) and n in (124, 125, 249, 250, 511, 512), "wrong group size")
    mask(indices, 1000 if n <= 125 else 2000 if n <= 250 else 4096)
    return tuple(
        keccak(encode(("uint32[]", "bytes32[]"), (indices[i:i+WIDTH], hashes[i:i+WIDTH])))
        for i in range(0, n, WIDTH)
    )


def expand(params, frame):
    """Recover the conventional votes tuple and compare each entry to its frame."""
    head, start, pages, payload = params
    indices, hashes = frame[5:7]
    check(tuple(pages) == digests(indices, hashes), "different page commitments")
    check(0 <= start < len(indices) and start % WIDTH == 0, "wrong start")
    end = min(start + WIDTH, len(indices))
    check(len(payload) == STRIDE * (end - start), "wrong slice size")
    raw = []
    for position, index in enumerate(range(start, end)):
        i = position * STRIDE
        check(int.from_bytes(payload[i:i+2], "big") == indices[index], "wrong voter")
        signature = payload[i+2:i+STRIDE]
        check(keccak(signature) == hashes[index], "different signature")
        raw.append(signature)
    return head, start, tuple(indices), tuple(hashes), tuple(raw)


def batches(head, indices, hashes, signatures):
    pages = digests(indices, hashes)
    check(len(signatures) == len(indices), "wrong number of signatures")
    for start in range(0, len(indices), WIDTH):
        payload = bytearray()
        for i in range(start, min(start + WIDTH, len(indices))):
            sig = signatures[i]
            check(len(sig) == STRIDE - 2 and keccak(sig) == hashes[i], "wrong signature")
            payload.extend(indices[i].to_bytes(2, "big"))
            payload.extend(sig)
        yield head, start, pages, bytes(payload)


def payloads(data):
    roots = data["roots"]
    yield "begin", 311, call("begin", (data["meta"],))
    for slot, frame in zip(range(312, 321), data["frames"], strict=True):
        check(frame[0][2] == slot, "wrong height")
        yield "openFrame", slot, call("openFrame", (roots[slot-1], frame))
        for values in batches(roots[slot], frame[5], frame[6], data["votes"][slot]):
            yield "votes", slot, call("votes", values)
