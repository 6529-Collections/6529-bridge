"""Differential Prague replay on two fixed signed histories. No RPC arguments."""

import argparse
import os
from pathlib import Path

from reader.codec import check
from research.r20_medium import replay
from research.r20_medium.__main__ import BLOCKS, CLOSED
from research.r20_native import turn
from research.r20_reuse.membership import inspect_change
from research.r20_turn64 import build as parent
from research.r20_turn64 import replay as trial
from research.r20_turn64.__main__ import save
from research.r20_turn64.source import load

from .adapter import adapter
from .build import build, dependencies, v25
from .compare import compare


def compare_turn(work, source, next_replay):
    print("turn-d", flush=True)
    loaded = turn.load(source, turn.PROFILE, CLOSED, BLOCKS, turn.PIN)
    change = inspect_change(loaded[3])
    old = v25.build(work / "turn-v25", turn.PIN)
    new = build(work / "turn-v26", turn.PIN)
    baseline = replay.replay(loaded, old)
    candidate = next_replay.replay(loaded, new)
    save(work / "turn-25.json", baseline)
    save(work / "turn-26.json", candidate)
    result = compare(baseline, candidate, loaded[4])
    result.update(change=change, templates=v25.fingerprint(new))
    print("turn-d", result["V26"]["accepted"], flush=True)
    return result


def compare_64(work, source, next_trial):
    loaded = load(source)
    old = parent.build(work / "base", loaded.pin)
    new = build(work / "fast", loaded.pin)
    result = {"templates": v25.fingerprint(new)}
    for suffix in (16, 8):
        runs = []
        for reuse in (True, False):
            label = ("reuse" if reuse else "full") + "-" + str(suffix)
            print(label, flush=True)
            baseline = trial.run(loaded, old, reuse, suffix)
            candidate = next_trial.run(loaded, new, reuse, suffix)
            save(work / (label + "-25.json"), baseline)
            save(work / (label + "-26.json"), candidate)
            result[label] = compare(baseline, candidate, loaded.frames)
            runs.append((baseline, candidate))
            print(label, result[label]["V26"]["maxUpdateGas"], flush=True)
        for reused, full in zip(*runs, strict=True):
            trial.compare(full, reused)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("turn64", type=Path)
    cli.add_argument("turnd", type=Path)
    cli.add_argument("work", type=Path)
    args = cli.parse_args()
    dependencies()
    work = args.work.resolve()
    check(
        not any(
            work.is_relative_to(path.resolve())
            for path in [v25.ROOT, args.turn64, args.turnd]
        ),
        "outside input trees",
    )
    v25.reserve(work.parent)
    work.mkdir()
    tmp = work / "temp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp))
    medium, fast = adapter(work)
    report = {
        "turn-d": compare_turn(work, args.turnd, medium),
        "64e": compare_64(work, args.turn64, fast),
    }
    digest = save(work / "summary.json", report)
    print("summary", digest, flush=True)
    check(
        digest == "8d70927615f04d8bca6f6a5fc94f0b2e429a761d5785c14b68061db8526e4aef",
        "unexpected replay digest",
    )


if __name__ == "__main__":
    main()
