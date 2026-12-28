"""Prepare direct, nonconsecutive SHS updates for the short native trial.

The evidence opens both old roots, the parent of T and two historical
checkpoints. The only complete signed blocks on this path are T..T+8.
The destination has already verified the old prefix and duty enrollment.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode

from reader.codec import blob, check, parse
from .shs_frames import FRAME, PRIOR, frame
from .shs_frontier import PREFIX, PREFIX_SHA, SUFFIX_SHA
from .shs_paths import build
from .shs_prefix import LAYOUT, save

LINK = f"({PRIOR},{PRIOR},bytes32,bytes[4],bytes[],bytes32[],{FRAME}[])"
RUNS = ["uint64[]", "uint64[]", "bytes[]"]
CASES = [(264, 36), (264, 37), (264, 38), (296, 38)]


def get_proof(item, key):
    check(item["key"] == key and item["member"] is True, "missing required state opening")
    return blob(item["state_proof"], None)


def openings(parent, epoch):
    fields = parent["consensus"]
    votes = fields["participation"]
    mixes = fields["randao_mix_by_producer_epoch"]
    return [
        get_proof(parent["proofs"]["finality"], "0x0c1a"),
        *(get_proof(votes[str(e)], f"0x0c19{e:016x}") for e in (epoch, epoch + 1)),
        *(get_proof(mixes[str(e)], f"0x0c11{e:016x}") for e in (epoch - 1, epoch, epoch + 1)),
    ]


def pack(rows, history, previous, epoch):
    end = epoch * 8
    check(36 <= epoch <= 38 and previous in (264, 288, 296) and previous < end, "unsupported advance")

    def row(slot):
        value = rows[slot - 288]
        check(value["slot"] == value["height"] == slot and value["rule"] == 2, "wrong slot")
        return value

    def point(slot):
        b = row(slot)
        return frame(b)[0], blob(b["header_fields_hash"])

    p = end + 15
    selected, middle, parent, target = row(end), row(end + 8), row(p), row(p + 1)
    require_final = {"epoch": epoch, "root": selected["root"]}
    check(parent["after"]["justified"] == require_final and target["after"]["finalized"] == require_final,
          "wrong finality transition")
    check(target["parent"] == parent["root"], "wrong transition parent")
    paths = [history.path(a, e) for a, e in ((previous, end), (287, end), (end, p), (end + 8, p))]
    link = (point(end), point(p), blob(middle["root"]), paths, openings(parent, epoch), history.frontier(p),
            [frame(row(i)) for i in range(p + 1, p + 10)])
    data = encode([LINK], [link])
    check(encode([LINK], decode([LINK], data)) == data and len(data) <= 131072, "unusable evidence")
    return data


def make(prefix, suffix):
    _, _, _, frames = decode(LAYOUT, prefix)
    rows = suffix["blocks"]
    check(len(frames) == 287 and len(rows) == 41, "different history length")
    history = build(frames, rows)
    before, epochs = zip(*CASES, strict=True)
    return encode(RUNS, [before, epochs, [pack(rows, history, h, e) for h, e in CASES]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suffix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prefix, payload = PREFIX.read_bytes(), args.suffix.read_bytes()
    check(sha256(prefix).hexdigest() == PREFIX_SHA and sha256(payload).hexdigest() == SUFFIX_SHA, "wrong trial")
    packed = make(prefix, parse(payload))
    save(args.output, packed)
    print("SHS 01 links", len(packed), "bytes, SHA256", sha256(packed).hexdigest())
    for h, e, data in zip(*decode(RUNS, packed), strict=True):
        print(h, e, len(data), sha256(data).hexdigest())
