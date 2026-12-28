"""Check the earlier signed six-seat branch against the revised proof boundary."""

import shutil
import sys
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_native.build import Clock
from tools.r19.compact import Builder, point, read, wire
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata, raw
from tools.r19.shs_cost import Lab

from .build import build
from .replay import NAME, ZERO, deploy, evidence, keys, submit
from .source import make_link

PIN = bytes.fromhex("a8b6f38912fc57c649e5a37d36a99c33c0628a67ec7b6342ec19ffde315fb0e4")


def link(b, previous, epoch):
    t = epoch + 2
    first, last = 8 * t, 8 * t + 7
    s = b.row(8 * epoch)
    p = b.row(first - 1)
    target, end = b.row(first), b.row(last)

    def openings(name, row):
        saved = read(b.material / (name + ".json"))
        check(
            saved["height"] == row["height"] and saved["root"] == row["root"],
            "wrong opening",
        )
        return saved["proofs"]

    prior = openings(f"p{t}", p)
    proofs = [raw(prior[k]) for k in keys(t, target["rule"] >= 3)]
    proofs[7:7] = [
        raw(openings(str(t), target)["0x0c1a"]),
        raw(openings(f"p{t + 1}", end)["0x0c1a"]),
    ]
    rows = [b.row(i) for i in range(first, last + 1)]
    check(
        all(
            r["slot"] == r["height"]
            and r["finalizedEpoch"] == epoch
            and r["finalizedRoot"] == s["root"]
            for r in rows
        ),
        "wrong legacy interval",
    )
    return (
        point(s),
        point(p),
        b.history(previous, s["height"]),
        wire.entries(b.lists[s["day"]]),
        [],
        proofs,
        [wire.frame(r) for r in rows],
    )


def run(dest, data, material):
    check(shutil.disk_usage(dest.parent).free > 19 * 2**30, "disk reserve")
    b = Builder(data, material)
    check(wire.pin(b.start) == PIN, "unexpected branch")
    first, second = link(b, 0, 33), link(b, 264, 37)
    clock = Clock(20746, 300000, tuple((i + 1, 288 * i) for i in range(18)), 18)
    lists = {day: wire.entries(b.lists[day]) for day in (20746, 20747)}
    frames = [wire.frame(b.row(h)) for h in range(1, 320)]
    openings = {}
    for name in ("p35", "35", "p36", "p39", "39", "p40"):
        row = read(material / (name + ".json"))
        openings[row["height"]] = row["proofs"]
    for expected, old, selected in ((first, 0, 264), (second, 264, 296)):
        built = make_link(
            clock, lists, frames[: selected + 23], openings, old, selected
        )
        check(evidence(expected) == evidence(built), "different generated evidence")
    out = build(dest, clock, PIN)
    with chain() as rpc:
        lab = Lab(rpc, out)
        deploy(lab, PIN, b.start)
        check(lab.call(NAME, "authorized", 20747) == ZERO, "premature authority")

        def replace_at(seq, i, value):
            return (*seq[:i], value, *seq[i + 1 :])

        def snapshot():
            return [
                lab.call(NAME, k, *a)
                for k, a in (
                    ("latest", ()),
                    ("authorized", (20747,)),
                    ("supportedSlot", ()),
                )
            ]

        def refuse(trial, reason):
            before = snapshot()
            lab.push(NAME, "advance", evidence(trial), seat=1, refused=reason)
            check(before == snapshot(), "refused input changed state")
            print("rejected", reason, lab.receipts[-1]["gas"])

        refuse(second, "BadRoster()")
        check(b.row(286)["currTargetWeight"] == 4, "not equality")
        refuse((*first[:-1], first[-1][:-1]), "BadLink()")
        refuse((*first[:-1], first[-1] + [wire.frame(b.row(288))]), "BadSequence()")
        refuse(replace_at(first, 4, second[3]), "BadSequence()")
        refuse(
            replace_at(first, 2, first[2][:-1] + bytes([first[2][-1] ^ 1])),
            "WrongHistory()",
        )
        refuse(
            replace_at(first, 5, replace_at(first[5], 7, first[5][8])), "WrongBlock()"
        )
        refuse(
            replace_at(first, 5, replace_at(first[5], 8, first[5][7])), "WrongBlock()"
        )
        changed = replace_at(first[-1][7], 4, [b""])
        refuse((*first[:-1], replace_at(first[-1], 7, changed)), "InvalidPoint()")
        for i, li in enumerate((first, second)):
            if i:
                check(
                    decode(["uint32", "bytes32"], lab.call(NAME, "effectiveRule", 264))
                    == (1, b.start[4][0]),
                    "wrong fix prefix",
                )
                d = calldata(lab.artifacts[NAME], "effectiveRule", 288)
                rpc(
                    "eth_call",
                    {"to": lab.addresses[NAME], "data": d},
                    "latest",
                    expected_error=hx(keccak(b"BadBlock()")[:4]),
                )
                refuse(replace_at(second, 3, first[3]), "WrongRoster()")
                refuse(replace_at(second, 2, first[2]), "BadPath()")
            row = b.row((33, 37)[i] * 8)
            endpoint = b.row(row["slot"] + 23)
            obs, totals = submit(lab, li, i + 1)
            check(
                obs[0][1] == raw(row["root"])
                and totals[0] == endpoint["currTargetWeight"],
                "wrong selected frame or tally",
            )
            check(
                lab.call(NAME, "authorized", 20747) == raw(b.lists[20747]["root"]),
                "wrong successor",
            )
            print(
                "accepted",
                obs[0][4],
                obs[1],
                obs[2],
                totals,
                len(evidence(li)) + 68,
                lab.receipts[-1]["gas"],
            )
            refuse(li, "BadSequence()")
        print(
            "two jumps incl deployments",
            sum(x["gas"] for x in lab.receipts if x["accepted"]),
        )
        # Extend to a day where native proposer eligibility uses retained
        # participation. The second roster is already installed.
        third = replace_at(link(b, 296, 69), 3, [])
        fourth = link(b, 552, 81)
        submit(lab, third, seat=1)
        check(
            len(fourth[5]) == 13 and b.row(664)["rule"] == 3,
            "missing proposer-window fixture",
        )
        refuse(replace_at(fourth, 5, fourth[5][:-1]), "BadOpening()")
        refuse(
            replace_at(fourth, 5, replace_at(fourth[5], 9, fourth[5][10])), "WrongKey()"
        )
        observed, totals = submit(lab, fourth, seat=2)
        check(
            observed[2] == 671 and totals[0] == b.row(671)["currTargetWeight"],
            "wrong window support",
        )
        print("proposer window", observed[0][4], totals, lab.receipts[-1]["gas"])


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
