"""Replay sealed V35 publication schedules on disposable loopback chains."""

import json
from argparse import ArgumentParser
from pathlib import Path
from time import perf_counter

from research.r20_resume.archive import CONTROLLER
from research.r20_wallet31.lab import START
from tools.r19.daily_cost import chain

from .build import CREATION, SOURCE_HASH, build
from .host import Exercise, stamp
from .native import (
    BOOTSTRAP,
    COMPARISON,
    CONTROLLER_CODE,
    MODULES,
    RUNS,
    history,
    profiles,
)


def qualify(source, receipts):
    start = perf_counter()
    states, facts, exports, report = history(source)
    runs, summary = profiles(receipts, states)
    output = {
        "scope": "Synthetic 1024g, V35, local Prague only. No remote finality or identity.",
        "chainId": 31337,
        "native": report,
        "comparison": COMPARISON,
        "profiles": summary,
        "controller": CONTROLLER,
        "bootstrap": BOOTSTRAP,
        "controllerCode": CONTROLLER_CODE,
        "modules": MODULES,
        "wallet31Source": SOURCE_HASH,
        "creation": CREATION,
        "inputsMs": stamp(start),
    }
    timer = perf_counter()
    artifacts = build()
    output["compileMs"] = stamp(timer)
    for name in RUNS:
        reuse = name == "reuse-4-8"
        with chain(timestamp=START) as rpc:
            trial = Exercise(rpc, artifacts, states, exports)
            d = output[name] = trial.replay(
                receipts / RUNS[name], runs[name], separate=reuse
            )
            print(name, "replayed", d["receipts"], d["publish"], flush=True)
            trial.deploy(generic=reuse)
            print(name, "readers", trial.deployments, flush=True)
            d["wallets"] = trial.sweep()
            pubs = summary[name]["publication"]
            if 264 in pubs or 5736 in pubs:
                d["earlier"] = trial.earlier(pubs[0])
            if reuse:
                d["example"] = trial.example
                d["facts"] = trial.records(facts)
                trial.controls(published_prior=False)
                trial.atomic()
            elif 6024 in pubs:
                trial.controls(published_prior=True)
            d.update(
                readers=trial.deployments,
                measured=trial.receipts,
                refused=trial.refusals,
            )
    output["wallMs"] = stamp(start)
    return output


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("receipts", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output file")
    output = qualify(args.source, args.receipts)
    with args.output.open("x", encoding="utf8") as f:
        json.dump(output, f, indent=2, sort_keys=True)
        f.write("\n")
    print("completed in ms", output["wallMs"])


if __name__ == "__main__":
    main()
