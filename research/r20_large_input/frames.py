"""Decode only the no-transaction bodies and full committees in the two trials."""

from eth_hash.auto import keccak

from finality.codec import h, root
from reader.codec import check, num, u
from tools.r19.native_relay import DAY_MS
from tools.r19.shs_archive import _affine


def sections(body):
    count = num(body[4:8])
    check(body[:4] == bytes.fromhex("41020001") and 1 <= count <= 3, "wrong body")
    pos, last = 8, 0
    for i in range(count):
        check(pos + 6 <= len(body), "short section")
        tag = num(body[pos : pos + 2])
        n = num(body[pos + 2 : pos + 6])
        check(
            last < tag <= 3
            and (i or tag == 1)
            and (1 <= n <= 16 if tag == 2 else n == 1),
            "wrong section order or item count",
        )
        pos += 6
        items = []
        for _ in range(n):
            check(pos + 4 <= len(body), "short item length")
            size = num(body[pos : pos + 4])
            pos += 4
            check(0 < size <= len(body) - pos, "truncated item")
            items.append(body[pos : pos + size])
            pos += size
        last = tag
        yield tag, items
    check(pos == len(body), "trailing bytes")


def aggregate(vote, slot, count):
    check((vote is None) == (slot == 1), "unexpected aggregate count")
    if vote is not None:
        check(
            count in (32, 128)
            and num(vote[:8]) == slot - 1
            and len(vote) == 254 + 2 * count
            and vote[152:-96] == u(1, 2) + u(count, 4) + u(1, 2) * count,
            "wrong native counts",
        )
    return vote


def checked_frame(data, state, txs, slot, count):
    """Recompute the body commitment before returning the original aggregate."""
    end = 422 + 25 * num(data[322:326])
    header = data[4:end]
    check(
        not txs
        and header[4:36] == state[0]
        and num(header[36:40]) == state[1]
        and num(header[48:56]) == state[2]
        and slot // 8 == state[4],
        "wrong header or unexpected transactions",
    )
    vote = None
    leaves = []
    for tag, items in sections(data[end:]):
        if tag == 1:
            context = (
                u(slot)
                + u(state[3])
                + u(state[4])
                + u(state[3] // DAY_MS, 4)
                + u(state[1], 4)
                + header[56:120]
            )
            check(
                len(items[0]) == 128 and items[0][:96] == context,
                "different block context",
            )
        if tag == 3:
            vote = items[0]
        hashes = [h("BodyItem.v1", tag, keccak(item)) for item in items]
        leaves.append(h("BodySectionLeaf.v1", tag, root("BodySection.v1", hashes)))
    aggregate(vote, slot, count)
    check(root("BodyRoot.v1", leaves) == header[248:280], "different body commitment")
    return (
        data,
        state,
        _affine(header[120:216]),
        _affine(header[-96:]),
        () if vote is None else (_affine(vote[-96:]),),
        (),
    ), vote
