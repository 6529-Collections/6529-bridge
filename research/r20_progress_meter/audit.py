"""Offline review of all interpreter results, state snapshots and relay packets."""

import json
import sys
from collections import Counter

from research.r20_catchup_meter.review import prague_total
from research.r20_large_meter.compare import group
from research.r20_large_meter.meter import BLOCK, check, m, priority, validate
from research.r20_modules_meter.audit import witness

from . import race, slots
from .evidence import windows
from .meter import dump, replacement
from .source import OUT, checked, inputs


def costs(doc, cases, history, contest):
    good = [p for p in cases if p[0]["accepted"]]
    bad = [p for p in cases if not p[0]["accepted"]]
    begin = history[0]["numbers"][0]
    end = history[-1]["numbers"][0]

    def phase(first, last):
        return [p for p in good if first <= p[0]["number"] < last]

    parts = {
        "initial": phase(0, begin),
        "handovers": phase(begin, end),
        "final": phase(end, cases[-1][0]["number"] + 1),
        "success": good,
        "refusals": bad,
    }
    check(
        all(
            prague_total([r for r, _ in rows]) == doc["costs"][k]
            for k, rows in parts.items()
        ),
        "Prague aggregate",
    )
    for i, t in enumerate(doc["transitions"]):
        block = history[i]["numbers"]
        link = [r for r, _ in good if r["number"] in block]
        other = [r for r, _ in phase(block[-1] + 1, history[i + 1]["numbers"][0])]
        check(
            t["epoch"] == history[i]["slot"] // 8
            and prague_total(link) == t["link"]
            and prague_total(other) == t["other"],
            "handover accounting",
        )
    check(
        Counter(r["refused"] for r, _ in bad)
        == {
            "AlreadyInstalled()": 3,
            "MissingPage()": 2,
            "WrongRoster()": 2,
            "MissingAuthority()": 1,
            "InvalidWeights()": 2,
            "BadSequence()": 5,
            "BadWitness()": 1,
            "WrongState()": 1,
        },
        "negative controls",
    )
    check(
        all(
            b["newSlots"] == 1 and b["stateBytes"] == 64
            for r, b in good
            if r["action"] == "R20Medium.prepare"
        ),
        "single memo slot",
    )
    by_id = {r["number"]: (r, b) for r, b in cases}
    phases = {k: group(v) for k, v in parts.items()}
    check(
        (phases["success"]["praguePeak"], phases["success"]["peakBytes"])
        == (doc["costs"]["peakGas"], doc["costs"]["peakBytes"]),
        "peak",
    )
    labels = sorted({r["action"].split(".")[-1] for r, _ in good})
    return {
        "costs": phases,
        "afterSetup": group(parts["handovers"] + parts["final"]),
        "methods": {
            k: group([p for p in good if p[0]["action"].endswith("." + k)])
            for k in labels
        },
        "raceCosts": {k: group([by_id[n]]) for k, n in contest["blocks"].items()},
        "winnerRelay": group(
            [p for p in good if p[0]["number"] in history[-1]["numbers"]]
        ),
        "deployments": {
            r["action"].split(".")[0]: {
                "runtime": b["runtimeBytes"],
                "charged": b["gasUsed"],
                "preRefund": b["preRefund"],
                "bytes": r["size"],
            }
            for r, b in good
            if r["contract"]
        },
    }


def audit(label, digest, output):
    priority()
    case, doc, frames, gaps, initial = inputs(label)
    record = json.loads(checked(OUT / label, "result.json", digest))
    check(
        record["source"] == case.source
        and record["build"] == case.compiled
        and record["program"] == m.REV
        and record["chain"] == 31337
        and record["blockLimit"] == BLOCK
        and record["empty"] == gaps,
        "conditions",
    )
    bills = record["calls"]
    cases = []
    for (row, _), bill, raw in zip(frames, bills, record["witnesses"], strict=True):
        validate(row, bill)
        witness(row, raw, bill)
        cases.append((row, bill))
    history, fix, final, state = windows(case, doc, frames, bills, initial)
    contest = race.verify(doc, frames, history, fix, final, state)
    check(
        record["slots"]
        == {k: m.hx(v) for k, v in slots.keys(case, doc, frames).items()},
        "storage layout",
    )
    slots.verify(doc, history, contest, frames, record["state"])
    pairs = {r["number"]: (r, b) for r, b in cases}
    for label_, alternative in zip(
        ("publish", "advance"), record["standby"], strict=True
    ):
        n = contest["blocks"][label_]
        check(alternative["number"] == n, "standby order")
        r, b = pairs[n]
        replacement(r, alternative["bill"], b)
    results = {
        "source": case.source,
        "build": case.compiled,
        "summary": case.summary,
        "artifact": case.artifact,
        "program": m.REV,
        "result": digest,
        "seats": case.seats,
        "history": history,
        "race": contest,
        "publications": doc["publications"],
        **costs(doc, cases, history, contest),
    }
    path = OUT / label / output
    check(path.resolve().parent == OUT / label, "fresh audit target")
    print("review", path, dump(path, results))
    print(results["costs"])


if __name__ == "__main__":
    audit(*sys.argv[1:])
