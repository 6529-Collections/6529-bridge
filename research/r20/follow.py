"""Compare short proofs of E304 and E312 to the later native replay, with one missed vote."""

import argparse
import json
from pathlib import Path

from eth_abi import decode

from reader.codec import blob, check, num, parse
from research.r20_native import replay as full
from research.r20_native.compare_day1 import verified_ffg
from tools.r19.daily_cost import chain, hx
from tools.r19.shs_cost import Lab

from . import extension
from .day_one import inspect_table, report
from .day_one_check import ROSTER_KEY, credit, entries, verified_openings
from .model import START, ZERO


def source(folder, previous):
    loaded = extension.load(folder, previous)
    _, _, _, lists, _, paths = loaded
    files = parse(extension.read(folder, "CLOSED.json", extension.CLOSED))["sha256"]

    def document(name):
        return parse(extension.read(folder, name, files[name]))

    states = document("history/states.json")
    actual = document("history/finalizations.json")
    values, counts = verified_openings(
        folder, paths, states, archive_pin=extension.CLOSED
    )
    roster = entries(20747, lists[20747], values[264][ROSTER_KEY])
    checks = [
        (319, 39, 55, 88000),
        (327, 40, 54, 70000),
        (328, 40, 62, 88500),
        (335, 41, None, 87500),
        (343, 42, None, 89000),
    ]
    for slot, epoch, wanted, w in checks:
        mask, amount = credit(values, lists[20747], slot, epoch, prior=slot == 328)
        check((wanted is None or mask == wanted) and amount == w, "late credit")
    expected = {
        320: (38, 39),
        327: (38, 39),
        328: (38, 39),
        335: (38, 39),
        336: (39, 41),
        343: (39, 41),
        344: (41, 42),
    }
    for slot, (final, justified) in expected.items():
        ff = values[slot]["0x0c1a"]
        for offset, epoch in ((45, justified), (85, final)):
            check(
                num(ff[offset : offset + 8]) == epoch
                and ff[offset + 8 : offset + 40] == blob(states[8 * epoch]["root"]),
                "wrong finality state",
            )
    check(
        actual[-2:]
        == [
            {"epoch": epoch, "at": seen, "root": states[epoch * 8]["root"]}
            for epoch, seen in ((39, 336), (41, 344))
        ]
        and len(actual) == 39
        and all(r["epoch"] != 40 for r in actual),
        "unexpected recorded epoch",
    )
    return loaded, roster, counts, actual


def reference(loaded, full_out, compact_out, actual):
    clock, pin, initial, lists, frames, paths = loaded
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, full_out)
        state = full.install(
            lab,
            clock,
            pin,
            initial,
            lists,
            frames,
            stops={263, 264, 279, 280, 287, 288, 319, 327, 328, 335, 336, 343, 344},
        )
        obs = state["observations"]
        check(len(obs) == len(actual) and 40 not in obs, "extra checkpoint")
        for rec in actual:
            o = obs[rec["epoch"]]
            check(
                o[0][1] == blob(rec["root"]) and o[1] == o[2] == rec["at"],
                "different recorded state",
            )
        lab.out = compact_out
        lab.push("R20Proofs", "constructor")
        checked = 0
        for slot, row in paths.items():
            if slot:
                verified_ffg(lab, state["heads"][slot][1], row["0x0c1a"])
                checked += 1
        check(checked == 91, "missing FFG proof")
        participants = [
            i
            for i, e in enumerate(lists[20747])
            if decode(["bool"], lab.call(full.NAME, "seen", 40, e[3]))[0]
        ]
        check(
            participants == [1, 2, 3, 4, 5]
            and lab.call(full.NAME, "observation", state["heads"][320][1]) == ZERO,
            "incorrect participation or checkpoint",
        )
        print(
            "full replay",
            len(frames),
            len(obs),
            checked,
            "voters",
            participants,
            flush=True,
        )
        return obs, report(lab)


def late(loaded, roster, expected, artifacts, dest):
    from research.r20_late import replay

    clock, pin, initial, lists, frames, paths = loaded
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, dest)
        replay.deploy(lab, pin, initial)
        rows = []
        for old, end, weight, limit in ((0, 264, 90000, 287), (264, 304, 88500, 328)):
            proof = replay.make_link(clock, lists, frames, paths, old, end)
            obs, totals = replay.submit(lab, proof, seat=1 + len(rows))
            peer = expected[end // 8]
            check(
                totals == (weight, 106500, 106500, 0)
                and obs[0][:-1] == peer[0][:-1]
                and obs[0][-1] == 22
                and obs[1] == end + 16
                and obs[2] == limit
                and obs[3] == peer[3],
                "incorrect late proof",
            )
            print("selected", end, limit, totals, lab.receipts[-1]["gas"], flush=True)
            if old == 0:
                inspect_table(lab, roster, lists[20746], obs, paths, artifacts)
            rows.append(
                {
                    "height": end,
                    "root": hx(obs[0][1]),
                    "realized": obs[1],
                    "support": obs[2],
                    "weight": weight,
                }
            )
        check(
            lab.call("R20Late", "observation", expected[38][0][10]) == ZERO,
            "promoted T",
        )
        return rows, report(lab)


def delayed(loaded, expected, dest, via):
    from research.r20_delayed import replay

    from .model import commitment

    clock, pin, initial, lists, frames, paths = loaded
    route = [(264, 90000, 287)]
    if via:
        route.append((304, 88500, 328))
    route.append((312, 89000, 343))
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, dest)
        replay.deploy(lab, pin, initial)
        old = 0
        seen = {}
        for i, (end, amount, through) in enumerate(route):
            link = replay.make_link(clock, lists, frames, paths, old, end)
            point, tally = replay.submit(lab, link, seat=1 + i % 2)
            full_point = expected[end // 8]
            check(
                point[0][:-1] == full_point[0][:-1]
                and point[0][-1] == 23
                and point[1] == full_point[1]
                and point[2] == through
                and point[3] == full_point[3]
                and tally == (amount, 106500, 106500, 0),
                "delayed comparison",
            )
            seen[end] = point
            print(
                "delayed",
                old,
                end,
                point[1],
                point[2],
                tally[0],
                lab.receipts[-1]["gas"],
                flush=True,
            )
            old = end
        for earlier in seen.values():
            check(
                lab.call(replay.NAME, "observation", earlier[0][1])
                == commitment(earlier),
                "earlier accepted root lost",
            )
        for k in (320, 328, 336, 343):
            tip = full.describe(frames[k - 1])[1]
            check(lab.call(replay.NAME, "observation", tip) == ZERO, "promoted support")
        check(
            (lab.call(replay.NAME, "observation", expected[38][0][1]) != ZERO) == via,
            "unexpected intermediate publication",
        )
        return seen[312], report(lab)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "previous", "contracts", "full", "short", "file"):
        cli.add_argument(name, type=Path)
    cli.add_argument("--late", type=Path)
    cli.add_argument("--delayed", type=Path)
    args = cli.parse_args()
    loaded, r, counts, actual = source(args.folder, args.previous)
    print("paths", counts, flush=True)
    expected, base = reference(loaded, args.full, args.short, actual)
    result = {"full": base, "openings": counts}
    if args.late:
        states, short = late(loaded, r, expected, args.contracts, args.late)
        result.update(accepted=states, late=short)
    if args.delayed:
        direct, one = delayed(loaded, expected, args.delayed, False)
        via, two = delayed(loaded, expected, args.delayed, True)
        check(direct == via and one["runtime"] == two["runtime"], "different 312")
        result.update(delayed={"direct": one, "via304": two, "root": hx(via[0][1])})
    with args.file.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2, sort_keys=True)
        out.write("\n")


if __name__ == "__main__":
    main()
