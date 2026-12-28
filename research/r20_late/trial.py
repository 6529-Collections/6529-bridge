"""Exercise two jumps and the sealed continuation in a disposable local EVM."""

import sys
from pathlib import Path

from reader.codec import check
from research.r20_native.day1 import load
from research.r20_native.replay import describe
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import Lab

from .replay import NAME, ZERO, deploy, evidence, make_link, submit


def run(out, archive, extension=None):
    if extension is None:
        source = load(archive)
    else:
        from research.r20.extension import load as continued

        source = continued(extension, archive)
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
                )
            ]

        def refuse(trial, reason):
            before = snapshot()
            lab.push(NAME, "advance", evidence(trial), seat=1, refused=reason)
            check(before == snapshot(), "refused input changed state")
            print("rejected", reason, lab.receipts[-1]["gas"])

        check(lab.call(NAME, "authorized", 20747) == ZERO, "premature authority")
        refuse(second, "BadSequence()")
        refuse((*first[:-1], [*first[-1], frames[287]]), "BadSequence()")
        accept(first, 1)
        refuse(first, "BadSequence()")
        suffix = second[-1]
        proofs = second[-2]
        refuse((*second[:-1], suffix[:-1]), "BadSequence()")
        refuse((*second[:-1], [*suffix, suffix[-1]]), "BadSequence()")
        bad_list = changed(second[3], 0, changed(second[3][0], 6, second[3][0][6] + 1))
        refuse(changed(second, 3, bad_list), "WrongRoster()")
        refuse(
            changed(second, 2, second[2][:-1] + bytes([second[2][-1] ^ 1])),
            "WrongHistory()",
        )
        for at, other in ((7, 8), (8, 10), (9, 11), (10, 8), (11, 9)):
            refuse(
                changed(second, 5, changed(proofs, at, proofs[other])), "WrongBlock()"
            )
        for field, missing in ((2, b""), (3, b""), (4, [b""])):
            terminal = changed(suffix[-1], field, missing)
            refuse((*second[:-1], [*suffix[:-1], terminal]), "InvalidPoint()")
        accept(second, 2)
        refuse(second, "BadSequence()")
        if extension:
            trial = make_link(clock, lists, frames, openings, 304, 320)
            refuse(trial, "BadOpening()")
        print(
            "accepted total including deployments",
            sum(r["gas"] for r in lab.receipts if r["accepted"]),
        )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
