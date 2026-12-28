"""Compare the two local readers without deploying any application consumer."""

import shutil
import sys
from pathlib import Path

from eth_abi import decode

from reader.codec import blob, check, num, parse
from research.r20_compact import replay as short
from research.r20_compact.source import make_link
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import Lab

from .day1 import load
from .replay import NAME, install


def verified_ffg(lab, head, proof):
    # Proof envelope, StateFields, registration metadata, key 0c1a and value tag.
    v = proof[510:659]
    check(len(v) == 149 and v[:4] == bytes.fromhex("0c1a0001"), "missing finality")
    points = [(num(v[i : i + 8]), v[i + 8 : i + 40]) for i in (5, 45, 85)]
    parsed = (v[4], *points, num(v[125:133]), num(v[133:141]), num(v[141:149]))
    check(
        lab.call("R20Proofs", "realized", head, proof, parsed) == b"", "wrong FFG proof"
    )
    return parsed


def compare(directory, full_out, compact_out):
    check(shutil.disk_usage(compact_out).free > 19 * 2**30, "disk reserve")
    clock, pin, initial, lists, frames, openings = load(directory)
    records = parse((directory / "history/finalizations.json").read_bytes())

    def link(old, end):
        return make_link(clock, lists, frames, openings, old, end)

    with chain() as rpc:
        lab = Lab(rpc, full_out)
        full = install(
            lab,
            clock,
            pin,
            initial,
            lists,
            frames,
            stops={263, 264, 279, 280, 287, 288, 319, 327},
        )
        observations = full["observations"]
        heads = full["heads"]
        seen = [
            i
            for i, row in enumerate(lists[20747])
            if decode(["bool"], lab.call(NAME, "seen", 40, row[3]))[0]
        ]
        check(seen == [1, 2, 3, 4, 5], "wrong missing voter")
        check(len(records) == len(observations), "different finalizations")
        checked = 0
        for rec in records:
            o = observations[rec["epoch"]]
            check(
                o[0][1] == blob(rec["root"]) and o[1] == o[2] == rec["at"],
                "different observation",
            )
            if rec["at"] in openings:
                proof = openings[rec["at"]]["0x0c1a"]
                check(
                    decode(["bool"], lab.call(NAME, "verifyRealization", o, proof))[0],
                    "realization",
                )
                checked += 1
        check(
            full["authorizations"][20747]
            == (observations[33][0][1], observations[33][0][10], 280, 280),
            "different handover",
        )
        print(
            "full",
            len(records),
            checked,
            len(lab.receipts),
            sum(x["gas"] for x in lab.receipts),
            flush=True,
        )
    with chain() as rpc:
        lab = Lab(rpc, compact_out)
        short.deploy(lab, pin, initial)
        ff = {
            slot: verified_ffg(lab, heads[slot][1], table["0x0c1a"])
            for slot, table in openings.items()
            if slot > 0
        }
        check(len(ff) == 75, "unexpected number of post-genesis records")
        check(
            ff[327][5] == 70000
            and ff[328][4] == 88500
            and ff[328][5] == 0
            and ff[328][3] == ff[327][3] == (38, observations[38][0][1]),
            "late inclusion timing",
        )
        print(
            "verified finality preimages",
            len(ff),
            ff[327][5],
            ff[328][4],
            "participation",
            seen,
            flush=True,
        )
        for i, (old, height) in enumerate(((0, 264), (264, 296))):
            data = link(old, height)
            compact, weights = short.submit(lab, data, seat=1 + i)
            full = observations[height // 8]
            check(
                compact[0][:-1] == full[0][:-1]
                and compact[0][-1] == 21
                and full[0][-1] == 20
                and compact[1] == full[1]
                and compact[2] == full[2] + 7
                and compact[3] == full[3],
                "different E",
            )
            print(
                "compact",
                height,
                compact[1:3],
                weights,
                len(short.evidence(data)) + 68,
                lab.receipts[-1]["gas"],
                flush=True,
            )
        print("total", sum(x["gas"] for x in lab.receipts), flush=True)
    # A fresh instance with the preceding old-day jump, no day-two state.
    with chain() as rpc:
        lab = Lab(rpc, compact_out)
        short.deploy(lab, pin, initial)
        short.submit(lab, link(0, 264), seat=2)
        before = lab.call(short.NAME, "latest")
        data = link(264, 304)
        weight = ff[327][5]
        w = sum(x[6] for x in lists[20747])
        x = sum(x[6] for x in lists[20747] if x[1])
        f = sum(x[6] for x in lists[20747] if x[2])
        minimum = max(2 * x, w - f) // 3 + 1
        check(weight < minimum, "unexpected sufficient support")
        lab.push(
            short.NAME, "advance", short.evidence(data), seat=1, refused="BadLink()"
        )
        check(
            lab.call(short.NAME, "latest") == before
            and lab.call(short.NAME, "observation", observations[38][0][1])
            == bytes(32),
            "rejected link changed state",
        )
        print(
            "refused",
            weight,
            minimum,
            len(short.evidence(data)) + 68,
            lab.receipts[-1]["gas"],
        )


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
