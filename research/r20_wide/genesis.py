"""Rehearse install from the sealed origin only. No signed history is loaded."""

import argparse
import json
import os
from pathlib import Path
from types import SimpleNamespace

from reader.codec import check
from research.r20.model import START
from research.r20_wide.run import adapt, delivery, harness, lab, patch
from research.r20_wide_input.source import ordered, pins, preflight
from tools.r19.daily_cost import chain

from .build import ROOT, dependencies, profile, reserve, verify


def rehearse(folder, b, run, clean):
    dependencies()
    run = run.resolve()
    check(
        not any(run.is_relative_to(p.resolve()) for p in (ROOT, b, folder)),
        "separate scratch required",
    )
    run.mkdir()
    reserve(run)
    tmp = run / "temp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp))
    spec = verify(b, 256)
    check(
        not clean or not spec.get("packed"), "diagnostic reserved for storage control"
    )
    check(pins()["bootstrap"] == profile(256), "origin")
    metadata, initial, pin = preflight(folder, 256)
    check(pin.hex() == profile(256), "bootstrap")
    first = metadata["firstRoster"]
    rows = {20746: ordered(first, 256)[0]}
    s = adapt(run, 256)
    L = delivery.delivery(run, 27, rows) if clean else lab(run, rows)
    with (
        chain(timestamp=START // 1000) as rpc,
        patch.object(harness, "artifact", delivery.artifact),
    ):
        local = L(rpc, b / "lab/work/foundry-out")
        data = SimpleNamespace(
            pin=pin, initial=initial, rows=rows, frames=[], paths={}, final={}
        )
        replay = s.Replay(local, data)
        print("pages", len(local.receipts), flush=True)
        replay.install(20746, 1)
        print("paid install", local.receipts[-1]["gas"], local.receipts[-1]["size"])
        (run / "setup.json").write_text(json.dumps(local.receipts, indent=2))
    reserve(run)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("build", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("--clean", action="store_true")
    args = cli.parse_args()
    rehearse(args.archive, args.build, args.work, args.clean)
