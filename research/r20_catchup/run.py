"""Exercise a single published jump across authenticated native handovers."""

import argparse
from itertools import pairwise
from pathlib import Path
from unittest.mock import patch

from reader.codec import check
from research.r20.day_one import report, totals
from research.r20.model import START, ZERO
from research.r20_large import transport
from research.r20_large_input import source
from research.r20_turn64.__main__ import save
from tools.r19 import shs_cost as harness
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import raw

from .build import NAME, VERSIONS, previous, verify
from .progress import FIRST, Book


def accepted(rows):
    return totals([r for r in rows if r["accepted"]])


def exercise(lab, loaded, stops, mode, version=30):
    b = Book(lab, loaded, stops, version)
    b.install(FIRST, 1)
    receipt = lab.receipts
    initial = accepted(receipt)
    print("initial", initial, flush=True)
    first = len(receipt)
    transitions = []
    anchors = [0]
    for i in range(21):
        slot = 288 * i + 264
        day = FIRST + i
        check(b.read("authorized", day + 1) == ZERO, "premature authority")
        start = len(receipt)
        if slot == 5736:
            b.refuse("MissingAuthority()", "reuse", *b.future(slot))
        if mode in ("seed", "race") and i == 0:
            how = "advance"
            anchors.append(slot)
        else:
            how = "handover"
        b.finish(slot, 1 + i % 2, how)
        after = len(receipt)
        check(b.read("table", day + 1) == ZERO * 6, "implicit installation")
        if mode == "release" and slot == 5736:
            b.release_fix(2)
            anchors.append(slot)
        b.open_next(slot, mode != "full", 2 - i % 2)
        transitions.append(
            {
                "epoch": slot // 8,
                "link": accepted(receipt[start:after]),
                "other": accepted(receipt[after:]),
            }
        )
        if i in (0, 18, 19, 20):
            print(
                "day",
                day,
                "slot",
                slot,
                "observations",
                len(b.publications),
                flush=True,
            )
    end = len(receipt)
    if mode == "race":
        anchors.append(6024)
        b.finish(6064, 2, "race")
    else:
        b.finish(6064, 2, "catchUp")
    anchors.append(6064)
    check(
        [(p["from"], p["to"]) for p in b.publications] == list(pairwise(anchors)),
        "wrong catch-up endpoints",
    )
    check(
        b.public == b.cursor and b.public[4] == 6064 and b.public[5] == 6064,
        "wrong final selection",
    )
    for row in b.confirmed:
        on_file = b.read("observation", raw(row["root"]))
        check(
            (on_file != ZERO) == (row["slot"] in anchors), "unexpected application root"
        )
    result = report(lab)
    good = [r for r in receipt if r["accepted"]]
    check(
        sum(r["action"] == NAME + ".prepare" for r in good)
        == (22 + int(mode == "race" and version < 32)) * (len(stops) - 1),
        "unexpected preparation count",
    )
    check(
        receipt[-1]["calldata"] == receipt[-2]["calldata"]
        and not receipt[-1]["accepted"]
        and receipt[-2]["accepted"]
        and receipt[-2]["seat"] != receipt[-1]["seat"],
        "duplicate delivery",
    )
    costs = {
        "initial": initial,
        "handovers": accepted(receipt[first:end]),
        "final": accepted(receipt[end:]),
        "success": totals(good),
        "peakGas": max(r["gas"] for r in good),
        "peakBytes": max(r["size"] for r in good),
        "refusals": totals([r for r in receipt if not r["accepted"]]),
    }
    check(
        costs["peakGas"] <= 16_000_000 and costs["peakBytes"] <= 125000, "trial limit"
    )
    for r in receipt:
        del r["simulationMs"], r["inclusionMs"]
    result.update(
        version=version,
        stops=stops,
        profile=mode,
        frontiers=b.confirmed,
        publications=b.publications,
        costs=costs,
        transitions=transitions,
    )
    return result


def cases(folder, build, work, n, stops, modes, version=30):
    spec = verify(build, n, version)
    check(
        stops
        and tuple(sorted(set(stops))) == stops
        and stops[0] > 0
        and stops[-1] == 8,
        "frame schedule",
    )
    check("closed" in source.pins(n), "sealed history required")
    check("race" not in modes or len(stops) > 1, "race needs preparation")
    if version >= 36:
        from research.r20_routine import budget

        budget.fresh(work, [folder, build])
    else:
        previous.fresh(work, [folder, build])
    loaded = source.load(folder)
    check(loaded.pin.hex() == spec["bootstrap"], "wrong profile")
    print("sealed", n, len(loaded.frames), len(loaded.final), flush=True)
    detail = {"build": spec, "stops": stops, "cases": {}}
    expected = None
    for label in modes:
        case = work / label
        case.mkdir()
        lab_type = transport.delivery(case, loaded.rows)
        with (
            patch.object(harness, "artifact", previous.artifact),
            chain(timestamp=START // 1000) as rpc,
        ):
            lab = lab_type(rpc, build / "lab/work/foundry-out")
            result = exercise(lab, loaded, stops, label, version)
        check(
            all(
                result["runtime"][k] == "0x" + v["runtime"]
                for k, v in spec["sizes"].items()
            ),
            "unexpected runtime",
        )
        values = [
            (r["slot"], r["root"], r["target"], r["support"], r["tally"])
            for r in result["frontiers"]
        ]
        if expected is None:
            expected = values
        check(values == expected, "different authenticated outcomes")
        digest = save(case / "run.json", result)
        detail["cases"][label] = {
            "receipts": digest,
            **result["costs"],
            "publications": result["publications"],
        }
        print(label, digest, result["costs"], flush=True)
        if version >= 36:
            budget.space(work)
        else:
            previous.reserve(work)
    print("archive", save(work / "summary.json", detail), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("build", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("n", type=int, choices=(256, 1024))
    cli.add_argument("--stops", nargs="+", type=int, default=[4, 8])
    cli.add_argument("--mode", choices=("reuse", "full", "seed", "release", "race"))
    cli.add_argument("--version", type=int, choices=VERSIONS, default=30)
    args = cli.parse_args()
    cases(
        args.archive.resolve(),
        args.build.resolve(),
        args.work.resolve(),
        args.n,
        tuple(args.stops),
        [args.mode] if args.mode else ["reuse", "full", "seed", "release"],
        args.version,
    )
