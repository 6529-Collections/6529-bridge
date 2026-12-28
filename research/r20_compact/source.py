"""Prepare a compact link from full certified-input CE without EVM prefix replay."""

from eth_hash.auto import keccak

from finality.codec import h, root
from reader.codec import blob, check, num, u
from research.r20_native.replay import describe

from .replay import keys


def point(frame):
    raw, state = frame[:2]
    end = 422 + 25 * num(raw[322:326])
    b = raw[4:end]
    slot, signed_root, state_root, _ = describe(frame)
    fields = h(
        "BlockHeaderFields.v1",
        state[0],
        state[1],
        slot,
        state[2],
        b[56:88],
        b[88:120],
        keccak(b[120:216]),
        b[248:280],
        b[280:312],
        len(raw) - end,
        1,
        keccak(b[318:-96]),
    )
    check(
        h("BlockRoot.v1", 1, state_root, fields) == signed_root, "different checkpoint"
    )
    return fields, state


def tx_item(frame):
    raw, txs = frame[0], frame[-1]
    end = 422 + 25 * num(raw[322:326])
    body = raw[end:]
    check(body[8:18] == bytes.fromhex("00010000000100000080"), "missing BlockContext")
    section = root(
        "BodySection.v1", [h("TxLeaf.v1", txid, keccak(sigs)) for txid, sigs in txs]
    )
    return body[18:146], section, len(txs)


def history(frames, old, end):
    """A.height is the zero-based index of height A+1, including empty sections."""
    check(0 <= old < end <= len(frames), "history endpoints")
    leaves, siblings = [], []
    for height in range(1, end + 1):
        frame = frames[height - 1]
        c, tr, n = tx_item(frame)
        check(frame[1][2] == height, "wrong history order")
        leaves.append(h("TxHistoryLeaf.v2", height, frame[1][3], keccak(c), tr, n))
    i = old
    while len(leaves) > 1:
        if i ^ 1 < len(leaves):
            siblings.append(leaves[i ^ 1])
        leaves = [
            h("MerkleNode.v1", leaves[j], leaves[j + 1])
            if j + 1 < len(leaves)
            else leaves[j]
            for j in range(0, len(leaves), 2)
        ]
        i //= 2
    check(
        h("TxHistory.v2", end, leaves[0]) == frames[end - 1][1][15],
        "different native history",
    )
    c, tr, n = tx_item(frames[old])
    return (
        bytes.fromhex("0101")
        + c
        + tr
        + u(n, 4)
        + u(len(siblings), 1)
        + b"".join(siblings)
    )


def make_link(
    clock, lists, frames, openings, old_height, selected_height, *, installed=False
):
    """openings[slot][lowercase hex key] is a native StateProof, hex or bytes."""
    check(0 <= old_height < selected_height <= len(frames) - 23, "short source")
    selected = frames[selected_height - 1]
    parent = frames[selected_height + 14]
    suffix = frames[selected_height + 15 : selected_height + 23]
    slot = describe(selected)[0]
    t = slot // 8 + 2
    day = clock.first_day + slot // clock.slots
    check(
        slot % 8 == 0
        and slot // clock.slots == (slot + 23) // clock.slots
        and describe(parent)[0] == slot + 15
        and all(describe(f)[0] == slot + 16 + i for i, f in enumerate(suffix)),
        "unsupported slot interval",
    )

    def proof(at, key):
        value = openings[at][key]
        return blob(value, None, limit=16384) if isinstance(value, str) else value

    proofs = [proof(slot + 15, k) for k in keys(t, suffix[0][1][1] >= 3)]
    proofs[7:7] = [proof(slot + 16, "0x0c1a"), proof(slot + 23, "0x0c1a")]
    return (
        point(selected),
        point(parent),
        history(frames, old_height, selected_height),
        [] if installed else lists[day],
        [],
        proofs,
        suffix,
    )
