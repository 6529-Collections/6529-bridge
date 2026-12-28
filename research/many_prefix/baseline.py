"""Extra public getter checks on the precommitted genesis list alone."""

import argparse
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h
from reader.codec import check, u
from tools.r19.daily_cost import chain
from tools.r19.scale_roster import permutation
from tools.r19.shs_cost import Lab

from .pages import opened
from .source import preflight, profile, read
from .window import Window, ZERO


def audit(lab, source, size):
    pins = profile(size)
    start = preflight(source, size)
    rows = opened(read(source, size)["firstRoster"], size)
    win = Window(lab, pins.anchor, start, size)
    check(win.read("plan") == pins.plan and win.read("configPin") == pins.config, "wrong constructor")
    win.supply(20746, rows)
    check(win.read("authorized", 20747) == ZERO and win.snapshot(0, rows) == 0, "unearned authorization")
    packed, = decode(["bytes"], lab.call("SeatBook", "activeWeights", 20746))
    check(packed == b"".join(u(row[-1]) for row in rows), "different active weights")
    ids, = decode(["bytes32[]"], lab.call("SeatBook", "idsRange", 20746, 0, size))
    check(ids == tuple(row[3] for row in rows), "identifier order")

    # A deterministic test seed exercises getters, without claiming any signed history.
    seed, network = keccak(start[1]), start[-1][0]
    order = permutation(network, size, 34, seed)
    for slot in range(272, 280):
        data = lab.call("SeatBook", "duty", 20746, network, slot, seed)
        indices, keys, weights = decode(["uint32[]", "bytes", "uint64[]"], data)
        check(indices == order[(slot - 272) * size // 8:(slot - 271) * size // 8], "different assignment")
        check(weights == tuple(rows[i][-1] for i in indices) and len(keys) == len(weights) * 128, "different duty")
        for i, index in enumerate(indices):
            public = keys[i * 128:(i + 1) * 128]
            check(public[16:64] + public[80:] == rows[index][5], "different ordered point")
        data = lab.call("SeatBook", "primary", 20746, network, slot, seed)
        index, kid, key = decode(["uint32", "bytes32", "bytes"], data)
        random = int.from_bytes(h("ChainProposer.v1", network, slot, seed), "big")
        draw = random % sum(row[-1] for row in rows)
        start_weight = sum(row[-1] for row in rows[:index])
        check(start_weight <= draw < start_weight + rows[index][-1] and rows[index][3] == kid
              and key[16:64] + key[80:] == rows[index][5], "different primary")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("size", type=int, choices=(2000, 4096))
    args = parser.parse_args()
    with chain() as rpc:
        run = Lab(rpc, args.artifacts)
        audit(run, args.profile, args.size)
    print("Verified genesis only", args.size, "positions,", len(run.receipts), "receipts,",
          sum(r["gas"] for r in run.receipts), "gas")
