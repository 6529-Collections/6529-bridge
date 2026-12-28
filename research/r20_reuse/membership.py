"""Compare a full replacement and the first reuse of the replacement.

This is a private compatibility test on the synthetic, accelerated time grid.
Use the old list under a finalized authority until its successor is proved.
Exercise permissionless sender replacement on both sides of the day.
"""

import argparse
import json
from pathlib import Path

from reader.codec import check, u
from research.r20 import local
from research.r20.day_one import report, totals
from research.r20.model import START, STEP, ZERO
from research.r20_compact.replay import evidence
from research.r20_native import turn
from tools.r19.daily_cost import chain, hx
from tools.r19.shs_cost import Lab

from .replay import NAME, deploy, pairs, table
from .tables import columns
from .walk import Walk

PLAN = "PairHandover"
CHANGE = 20766
FIX = 5736
FRESH = 5768
SECOND = 6024
END = 6056


def inspect_change(lists):
    old, new, later = [lists[d] for d in range(CHANGE - 1, CHANGE + 2)]
    check([len(old), len(new), len(later)] == [6, 5, 5], "unexpected membership")

    def ids(entries):
        return [(e[3], e[4], e[0]) for e in entries]

    removed = [i for i, row in enumerate(ids(old)) if row not in ids(new)]
    check(
        len(removed) == 1
        and ids(new) == ids(old[: removed[0]] + old[removed[0] + 1 :])
        and ids(new) == ids(later),
        "unexpected pair order",
    )
    check(
        pairs(old) != pairs(new) == pairs(later)
        and all(a[-1] != b[-1] for a, b in zip(new, later, strict=True)),
        "unexpected cache condition",
    )
    return {
        "removedIndex": removed[0],
        "removedKey": hx(old[removed[0]][3]),
        "lists": [
            {
                "count": len(x),
                "W": sum(y[-1] for y in x),
                "ids": hx(pairs(x)),
                "weights": hx(columns(x)[0][1]),
            }
            for x in (old, new, later)
        ],
    }


def advance_clock(lab, slot):
    local.advance_time(lab.rpc, (START + (slot + 23) * STEP) // 1000 + 60)


def plan_at(walk, slot, day):
    m, rows = columns(walk.lists[day])
    p, r = (
        walk.paths[slot][hx(bytes.fromhex(k) + u(day, 4))] for k in ("0c29", "0c17")
    )
    return m, (p, r, rows)


def refused(lab, day, error, method, *args, seat=1):
    def snapshot():
        return (
            lab.call(NAME, "latest"),
            lab.call(NAME, "supportedSlot"),
            lab.call(NAME, "authorized", day),
            lab.call(NAME, "table", day),
        )

    before = snapshot()
    lab.push(NAME, method, *args, seat=seat, refused=error)
    check(before == snapshot(), "refusal changed state")


def switch(walk, day, slot, after, *, reuse):
    lab = walk.lab
    meta, args = plan_at(walk, slot, day)
    check(lab.call(NAME, "authorized", day) == ZERO, "unauthorized schedule")
    refused(lab, day, "MissingAuthority()", "reuse", *args)
    advance_clock(lab, slot)
    obs = walk.advance(slot, 1)
    old = obs[0][9]
    new = lab.call(NAME, "authorized", day)
    check(
        obs[1:3] == (slot + 16, slot + 23)
        and obs[2] + 1 == (day - walk.clock.first_day) * 288
        and new != ZERO
        and old != new,
        "unexpected authority change",
    )
    local.open_plan(lab, obs, day, *args[:2], meta, contract=PLAN, getter="pairTable")
    check(lab.call(PLAN, "pairRoots", day) == old + new, "old and next")
    check(lab.call(NAME, "table", day) == ZERO * 6, "automatic list installation")
    rows = walk.lists[day]
    charges = []
    if reuse:
        check(day == CHANGE + 1, "only same identities may be reused")
        prior = columns(walk.lists[day - 1])[1]
        refused(lab, day, "InvalidWeights()", "reuse", *args[:2], prior)
        lab.push(NAME, "reuse", *args, seat=2, preview=1)
        charges.append(lab.receipts[-1])
        check(
            lab.call(NAME, "table", day) == table(rows, new, day - 1),
            "wrong cache source",
        )
    elif day == CHANGE:
        refused(lab, day, "NeedNewList()", "reuse", *args, seat=2)
        check(lab.call(NAME, "table", day) == ZERO * 6, "changed list was reused")
    advance_clock(lab, after)
    link = walk.build(after)
    check(len(link[3]) == (0 if reuse else 5), "wrong transport choice")
    if not reuse:
        for bad in (
            [],
            walk.lists[day - 1],
            [(*rows[0][:-1], rows[0][-1] + 1), *rows[1:]],
        ):
            refused(
                lab,
                day,
                "WrongRoster()",
                "advance",
                evidence((*link[:3], bad, *link[4:])),
            )
    # The first relayer only previews the actual payload. A second delivers
    # it unchanged. A repeat by the first cannot advance the checkpoint.
    walk.submit(link, 2)
    accepted = lab.receipts[-1]
    charges.append(accepted)
    refused(lab, day, "BadSequence()", "advance", evidence(link))
    check(
        accepted["preview"] == 1
        and accepted["calldata"] == lab.receipts[-1]["calldata"]
        and lab.call(NAME, "table", day) == table(rows, new, day - 1 if reuse else 0),
        "relay continuation or table",
    )
    return totals(charges)


def session(loaded, options, reuse):
    _, pin, initial, lists, frames, _ = loaded
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, options.archive)
        deploy(lab, pin, initial)
        trusted = local.origin(
            lab, NAME, pin, initial[-1][0], initial[4][-1], verifier_version=24
        )
        lab.out = options.artifacts
        lab.push(PLAN, "constructor", trusted, START, STEP, 79200000)
        walk = Walk(lab, loaded)
        for i, slot in enumerate(range(264, FIX, 288)):
            advance_clock(lab, slot)
            walk.advance(slot, 1 + i % 2)
        change = switch(walk, CHANGE, FIX, FRESH, reuse=False)
        weight = switch(walk, CHANGE + 1, SECOND, END, reuse=reuse)
        check(
            lab.call(NAME, "table", CHANGE)
            == table(lists[CHANGE], frames[FRESH - 1][1][11], 0),
            "replacement superseded",
        )
        return dict(
            membership=change, weight=weight, history=walk.published, **report(lab)
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--seal", required=True)
    p.add_argument("--blocks", required=True)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--artifacts", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    opt = p.parse_args()
    check(not opt.output.exists(), "output exists")
    loaded = turn.load(opt.source, turn.PROFILE, opt.seal, opt.blocks, turn.PIN)
    detail = inspect_change(loaded[3])
    print("verified", detail, flush=True)
    cold = session(loaded, opt, False)
    print("replacement", cold["membership"], cold["weight"], flush=True)
    warm = session(loaded, opt, True)
    check(
        cold["membership"] == warm["membership"]
        and cold["runtime"] == warm["runtime"]
        and len(cold["history"]) == 23,
        "different inputs",
    )
    for a, b in zip(cold["history"], warm["history"], strict=True):
        check(
            all(
                a[k] == b[k]
                for k in (
                    "stored",
                    "source",
                    "slot",
                    "realizedAt",
                    "supportedThrough",
                    "abi",
                    "day",
                    "height",
                    "tally",
                    "rule",
                    "nextRoot",
                )
            ),
            "different finalized event",
        )
    print("reused", warm["weight"])
    with opt.output.open("x", encoding="utf-8") as f:
        json.dump(
            {
                "scope": "local signed synthetic history, one change and one reweighting",
                "sourceProfile": turn.PROFILE,
                "sourceSeal": opt.seal,
                "pin": hx(turn.PIN),
                "membership": detail,
                "fullLists": cold,
                "reused": warm,
            },
            f,
            indent=2,
        )
        f.write("\n")


if __name__ == "__main__":
    main()
