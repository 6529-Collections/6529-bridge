"""Encode the three ordered direct updates for synthetic rotation trial 03.

The first update stops at the last old-day block. The second includes the
new enrollment and first new-day block before its direct link. The third
adds the earlier participation proofs required at the next epoch boundary.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode

from reader.codec import blob, check, u
from . import rotation_frames, rotation_prefix, shs_frames, shs_links
from .shs_prefix import save

CROSS = f"(bytes32,{rotation_prefix.SETUP},{shs_frames.FRAME},{shs_links.LINK})"
RUNS = shs_links.RUNS
CASES = ((264, 69), (552, 73), (584, 74))


def openings(parent, epoch):
    proofs = shs_links.openings(parent, epoch)
    if epoch == 74:
        participation = parent["consensus"]["participation"]
        proofs.extend(shs_links.get_proof(participation[str(e)], f"0x0c19{e:016x}") for e in range(70, 74))
    return proofs


def pack(rows, history, batch, setup, previous, epoch):
    check((previous, epoch) in CASES, "unsupported rotation interval")
    tag = CASES.index((previous, epoch)) + 1
    end = epoch * 8
    p = end + 15
    first = rotation_frames.FIRST
    anchor = 287 if tag == 1 else 576

    def row(slot):
        b = rows[slot - first]
        check(b["slot"] == b["height"] == slot and b["rule"] == 1 + slot // 288, "different slot")
        return b

    def point(slot):
        return batch[slot - first][0], blob(row(slot)["header_fields_hash"])

    parent, target = row(p), row(p + 1)
    checkpoint = dict(epoch=epoch, root=row(end)["root"])
    check(parent["after"]["justified"] == target["after"]["finalized"] == checkpoint
          and target["parent"] == parent["root"], "different finality transition")
    paths = [history.path(a, e) for a, e in ((previous, end), (anchor, end), (end, p), (end + 8, p))]
    count = 8 if tag == 1 else 9
    start = p + 1 - first
    frames = batch[start:start + count]
    check(tuple(f[0][2] for f in frames) == tuple(range(p + 1, p + 1 + count)), "incomplete signed window")

    proofs = openings(parent, epoch)
    keys = [b"\x0c\x1a", *(b"\x0c\x19" + u(e) for e in (epoch, epoch + 1)),
            *(b"\x0c\x11" + u(e) for e in (epoch - 1, epoch, epoch + 1))]
    if tag == 3:
        keys.extend(b"\x0c\x19" + u(e) for e in range(70, 74))
    for key, proof in zip(keys, proofs, strict=True):
        rotation_frames._member(parent, batch[p - first][0], key, proof)
    link = (point(end), point(p), blob(row(end + 8)["root"]), paths, proofs, history.frontier(p), frames)
    if tag == 2:
        layout = CROSS
        payload = (blob(row(575)["root"]), setup, batch[576 - first], link)
    else:
        layout, payload = shs_links.LINK, link
    encoded = encode([layout], [payload])
    check(len(encoded) + 1 <= 131072 and encode([layout], decode([layout], encoded)) == encoded,
          "unusable rotation link")
    return bytes([tag]) + encoded


def make(source, prefix):
    rows, history, batch, _, second = rotation_frames.build(source, prefix)
    setup, = decode([rotation_prefix.SETUP], second)
    starts, epochs = zip(*CASES, strict=True)
    proofs = [pack(rows, history, batch, setup, h, e) for h, e in CASES]
    return encode(RUNS, [starts, epochs, proofs])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = make(args.source, args.prefix.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    save(args.output, data)
    print("links-03.abi", len(data), sha256(data).hexdigest())
    for height, epoch, proof in zip(*decode(RUNS, data), strict=True):
        print(height, epoch, len(proof), sha256(proof).hexdigest())
