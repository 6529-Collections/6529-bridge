"""Separate day-zero controls using the repository's 30-second unit-weight sample.

This cannot authenticate a Trial 05 checkpoint. It exercises grouped counts
and the point cache against nine signed aggregate items, including one omission.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h
from reader.codec import check
from research.long_link.build import ROOT
from tools.r19 import native_relay as wire
from tools.r19.daily_cost import chain
from tools.r19.scale_link import CAPSULE
from tools.r19.scale_roster import permutation
from tools.r19.shs_cost import Lab

from .window import Window

DIGEST = "9a098425c4f83d5b54d444d76b3f76a740582c9bbe3589daed07d284a02f7750"


def sample():
    data = (ROOT / "fixtures/r19/compact/scale-1000.abi").read_bytes()
    check(sha256(data).hexdigest() == DIGEST, "different scale sample")
    start, setup, votes, _, _ = decode(CAPSULE, data)
    points, duties = {}, []
    for first, last in zip(votes[::2], votes[1::2], strict=True):
        seed, item, offset, keys = decode(["bytes32", "bytes", "uint32", "bytes"], first[4:])
        repeat, actual, affine = decode(["bytes32", "bytes", "bytes"], last[4:])
        check((seed, item, offset) == (repeat, actual, 0) and len(keys) == 125 * 144, "different cached keys")
        duties.append((seed, item, affine))
        for i in range(0, len(keys), 144):
            pubkey = keys[i:i+48]
            points[h("KeyId.v1", 4, keccak(pubkey))] = pubkey, keys[i+48:i+144]
    packed = b"".join(decode(["uint32", "bytes", "bytes"], call[4:])[1] for call in setup[:2])
    rows = []
    for i in range(0, len(packed), 73):
        kid = packed[i:i+32]
        key, point = points[kid]
        check(packed[i+64:i+73] == bytes.fromhex("000000000000000102"), "wrong flags")
        rows.append((packed[i+32:i+64], True, False, kid, key, point, 1))
    check(len(points) == len(rows) == 1000 and len(duties) == 9, "different sample")
    return start, rows, duties


def run(artifacts):
    start, rows, duties = sample()
    network, root = start[-1][0], start[-1][11]
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        win = Window(lab, wire.pin(start), start)
        win.supply(20746, rows)
        check(win.snapshot(1, rows) == 0, "unearned participation")
        win._bind("NativeEvidence", "verifier")
        for slot, (seed, item, affine) in enumerate(duties, 63):
            check(slot == int.from_bytes(item[:8], "big"), "different duty")
            result = lab.call("SeatBook", "duty", 20746, network, slot, seed)
            indices, keys, weights = decode(["uint32[]", "bytes", "uint64[]"], result)
            before = slot % 8 * 125
            expected = permutation(network, 1000, slot // 8, seed)[before:before+125]
            check(indices == expected and weights == (1,) * 125, "different native draw")
            answer = lab.call("NativeEvidence", "voteEvidence", item, affine, network, root, keys)
            check(int.from_bytes(answer[-32:], "big") == (1 << 125) - 1 - (slot == 65), "wrong participation")
            raw = lab.call("SeatBook", "primary", 20746, network, slot, seed)
            pos, kid, key = decode(["uint32", "bytes32", "bytes"], raw)
            expected = int.from_bytes(h("ChainProposer.v1", network, slot, seed), "big") % 1000
            check(pos == expected and kid == rows[pos][3] and key[16:64]+key[80:] == rows[pos][5],
                  "different proposer or key")
    print("Verified nine public grouped votes and one omission. No checkpoint replayed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifacts", type=Path)
    run(parser.parse_args().artifacts)
