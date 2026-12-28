"""Exercise independent progress paths on the first signed handover only."""

import argparse
from pathlib import Path
from unittest.mock import patch

from eth_abi import decode

from reader.codec import check, num
from research.r20.day_one import report
from research.r20.model import START, ZERO
from research.r20_native.replay import describe
from research.r20_turn64.__main__ import save
from tools.r19 import shs_cost as harness
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import STATE, raw

from .build import artifact, fresh, source, verify
from .run import adapters
from .transport import PREPARED, delivery, envelope, roster


def exercise(folder, build, work):
    verify(build, 256)
    fresh(work, [build, folder])
    impl = adapters(work, 256, (4, 8))
    loaded = source.load(folder)
    lab_type = delivery(work, loaded.rows)
    with (
        chain(timestamp=START // 1000) as rpc,
        patch.object(harness, "artifact", artifact),
    ):
        lab = lab_type(rpc, build / "lab/work/foundry-out")
        session = impl.Replay(lab, loaded)
        session.install(20746, 1)
        master = session.read("latest")
        root = describe(loaded.frames[263])[1]
        first = session.link(264, warm=True)
        rows = roster.weights(loaded.rows[20746])

        def step(a, b, memo=b""):
            return envelope(first, rows, memo, a, b)

        def snapshot():
            check(
                session.read("latest") == master
                and num(session.read("supportedSlot")) == 0
                and session.read("observation", root) == ZERO
                and session.read("authorized", 20747) == ZERO,
                "premature publish",
            )

        def prepare(data, actor):
            _, logs = session.send("prepare", data, seat=actor)
            check(
                len(logs) == 1 and logs[0]["topics"][0] == PREPARED, "missing progress"
            )
            check(
                num(session.read("prepared", raw(logs[0]["topics"][3]))) == 1,
                "digest absent",
            )
            snapshot()
            return decode(["bytes"], raw(logs[0]["data"]))[0]

        session.refuse("BadSequence()", "advance", step(0, 3))
        snapshot()
        old = prepare(step(0, 3), 1)
        alternative = prepare(step(0, 2), 2)
        check(old != alternative, "different cursors")
        session.refuse("BadSequence()", "prepare", step(3, 8, old))
        snapshot()
        next_state = prepare(step(3, 5, old), 2)
        output, _ = session.send("advance", step(5, 8, next_state), seat=1)
        selected = decode([STATE], output)[0]
        check(
            session.read("latest") == output
            and selected[1] == root
            and selected[-1] == 29
            and num(session.read("supportedSlot")) == 287
            and session.read("observation", root) != ZERO
            and session.read("authorized", 20747) == first[0][1][12] != ZERO,
            "missing publication",
        )
        session.refuse("BadSequence()", "advance", step(2, 8, alternative))
        check(session.read("latest") == output, "stale progress")
        results = report(lab)
        for entry in results["receipts"]:
            del entry["simulationMs"], entry["inclusionMs"]
        results.update(version=29, profile="concurrent")
        print(save(work / "run.json", results))
        print(
            [
                (r["action"], r["seat"], r["refused"], r["gas"])
                for r in results["receipts"][-7:]
            ]
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("build", type=Path)
    cli.add_argument("work", type=Path)
    args = cli.parse_args()
    exercise(args.archive.resolve(), args.build.resolve(), args.work.resolve())
