"""Check direct and overlapping proof paths in separate disposable local chains."""

import sys
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.r20.extension import load
from research.r20_native.replay import describe
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import Lab

from .replay import NAME, ZERO, deploy, evidence, make_link, submit


def run(out, archive, extension):
    source = load(extension, archive)
    direct = exercise(out, source, False)
    overlap = exercise(out, source, True)
    check(direct == overlap, "observation changed with origin")


def exercise(out, source, overlap):
    clock, pin, initial, lists, frames, openings = source
    first, second = [
        make_link(clock, lists, frames, openings, parent, selected)
        for parent, selected in ((0, 264), (264, 304))
    ]
    with chain() as rpc:
        lab = Lab(rpc, out)
        deploy(lab, pin, initial)
        target = describe(frames[319])[1]

        def accept(li, seat):
            obs, weights = submit(lab, li, seat)
            print(
                "accepted",
                obs[0][4],
                obs[1],
                obs[2],
                weights,
                len(evidence(li)) + 68,
                lab.receipts[-1]["gas"],
            )
            check(
                lab.call(NAME, "observation", target) == ZERO,
                "published unfinalized 320",
            )
            check(
                obs[0][1] == describe(frames[obs[0][4] - 1])[1], "wrong selected root"
            )
            check(
                lab.call(NAME, "authorized", 20747) == second[0][1][11],
                "wrong day two authority",
            )
            check(lab.call(NAME, "authorized", 20748) == ZERO, "unearned successor")
            check(
                weights
                == ({264: 90000, 304: 88500, 312: 89000}[obs[0][4]], 106500, 106500, 0),
                "wrong weight",
            )
            return obs

        def changed(seq, i, value):
            return (*seq[:i], value, *seq[i + 1 :])

        def snapshot():
            return [
                lab.call(NAME, k, *a)
                for k, a in (
                    ("latest", ()),
                    ("authorized", (20747,)),
                    ("supportedSlot", ()),
                    ("lastHeight", ()),
                    ("authorized", (20748,)),
                    ("observation", (target,)),
                    ("observation", (describe(frames[303])[1],)),
                    ("observation", (describe(frames[311])[1],)),
                )
            ]

        def refuse(trial, reason):
            before = snapshot()
            lab.push(NAME, "advance", evidence(trial), seat=1, refused=reason)
            check(before == snapshot(), "refused input changed state")
            print("rejected", reason, lab.receipts[-1]["gas"])

        check(lab.call(NAME, "authorized", 20747) == ZERO, "premature authority")
        accept(first, 1)
        if overlap:
            earlier = accept(second, 2)
            refuse(make_link(clock, lists, frames, openings, 304, 320), "BadOpening()")
        selected = make_link(
            clock, lists, frames, openings, 304 if overlap else 264, 312
        )
        proofs = selected[-2]
        suffix = selected[-1]

        def flip(wire):
            return wire[:-1] + bytes([wire[-1] ^ 1])

        refuse(changed(selected, 2, flip(selected[2])), "WrongHistory()")
        for i in (10, 11, 12):
            refuse(
                changed(selected, 5, changed(proofs, i, flip(proofs[i]))),
                "WrongHistory()",
            )
        refuse(changed(selected, 5, proofs[:-1]), "BadOpening()")
        for i, other in ((1, 2), (2, 1), (3, 9), (9, 3), (4, 5)):
            refuse(
                changed(selected, 5, changed(proofs, i, proofs[other])), "WrongKey()"
            )
        for i, other in ((7, 8), (8, 7)):
            refuse(
                changed(selected, 5, changed(proofs, i, proofs[other])), "WrongBlock()"
            )
        refuse((*selected[:-1], suffix[:-1]), "BadSequence()")
        refuse((*selected[:-1], [*suffix, frames[343]]), "BadSequence()")
        refuse(
            (*selected[:-1], [*suffix[:-1], changed(suffix[-1], 3, b"")]),
            "InvalidPoint()",
        )
        if overlap:
            # Exercise each overlap comparison in the pure helper without
            # overwriting storage or changing the authenticated source.
            old = earlier[0]
            _, root, state_root, _ = describe(frames[311])
            state = frames[311][1]
            e = (
                state[0],
                root,
                state_root,
                39,
                312,
                312,
                state[3],
                2,
                state[-1],
                state[11],
                ZERO,
                23,
            )
            eligible = [entry[6] if entry[1] else 0 for entry in lists[20747]]
            terminal = describe(frames[327])[1]
            data = (
                old,
                e,
                state,
                frames[334][1],
                describe(frames[334])[1],
                terminal,
                eligible,
                (106500, 106500, 0, True),
            )
            name = "DelayedProofs"
            check(
                lab.call(name, "base", data, selected[2], proofs), "missing base result"
            )
            for alt in (
                changed(data, 5, flip(terminal)),
                changed(data, 0, changed(old, 10, flip(old[10]))),
            ):
                call = calldata(lab.artifacts[name], "base", alt, selected[2], proofs)
                rpc(
                    "eth_call",
                    {"to": lab.addresses[name], "data": call},
                    "latest",
                    expected_error=hx(keccak(b"BadOpening()")[:4]),
                )
            print("matched overlap and refused changed continuation and terminal")
        result = accept(selected, 1 if overlap else 2)
        refuse(selected, "BadSequence()")
        print(
            "accepted total including deployments",
            sum(r["gas"] for r in lab.receipts if r["accepted"]),
        )
        return result


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
