"""Isolated duplicate test. No registration, state proof or signatures."""

from pathlib import Path
import sys

from eth_abi import decode

from reader.codec import check
from tools.r19.shs_cost import Lab, chain
from .install import inputs, permutation


def run(archive, out):
    table, _, _ = inputs(archive, 1000)
    first, last = table.pages[0], table.pages[1][:184]
    with chain() as rpc:
        lab = Lab(rpc, out)
        lab.push("OrderProbe", "constructor")

        def trial(a, b, expected):
            order = permutation((a, b))
            check(len(order) == 606 and {int.from_bytes(order[i:i+2], "big") for i in range(0, 606, 2)}
                  == set(range(303)), "incomplete permutation")
            result, = decode(["bool"], lab.call("OrderProbe", "check", a, b, order))
            check(result is expected, "wrong key ordering verdict")

        trial(first, last, True)
        # One key reused within the same row, on another seat, or across
        # pages. The supplied ordinal permutation is still exhaustive.
        trial(first[:72] + first[32:72] + first[112:], last, False)
        trial(first[:216] + first[32:72] + first[256:], last, False)
        trial(first, last[:112] + first[32:72] + last[152:], False)
        trial(first, last, True)
        print("Two valid permutations, three complete permutations with duplicate key material refused.")


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
