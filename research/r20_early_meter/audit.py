"""Recheck the pinned interpreter report without executing additional calls."""

import json
import sys
from collections import Counter

from research.r20_catchup_meter.review import prague_total
from research.r20_large_meter.compare import group
from research.r20_large_meter.meter import BLOCK, check, m, priority, validate
from research.r20_modules_meter.audit import witness
from research.r20_progress_meter.meter import replacement

from .evidence import verify
from .meter import BUILD, DESTINATIONS, SOURCE, SUMMARY, dump, inputs


def audit(pin, name):
    priority()
    doc, frames, gaps, initial = inputs()
    (path,) = [
        root / "result.json"
        for root, _ in DESTINATIONS
        if (root / "result.json").is_file()
    ]
    check(path.resolve() == path, "output location")
    report = json.loads(m.read(path, pin))
    check(
        report["program"] == m.REV
        and report["chain"] == 31337
        and report["blockLimit"] == BLOCK
        and report["source"] == SOURCE
        and report["build"] == BUILD
        and report["summary"] == SUMMARY
        and report["empty"] == gaps,
        "run",
    )
    accepted = []
    refused = []
    bills = report["calls"]
    for (row, _), bill, raw in zip(frames, bills, report["witnesses"], strict=True):
        validate(row, bill)
        witness(row, raw, bill)
        (accepted if row["accepted"] else refused).append((row, bill))
    replacement(accepted[-1][0], report["standby"], accepted[-1][1])
    check(
        Counter(r["refused"] for r, b in refused)
        == {
            "AlreadyInstalled()": 2,
            "MissingPage()": 2,
            "WrongRoster()": 1,
            "MissingAuthority()": 1,
            "InvalidWeights()": 2,
            "BadSequence()": 3,
            "WrongAncestor()": 1,
            "BadWitness()": 1,
        },
        "controls",
    )
    phases = {
        "initial": accepted[:24],
        "handovers": accepted[24:-1],
        "final": accepted[-1:],
        "success": accepted,
        "refusals": refused,
    }
    check(
        all(
            prague_total([r for r, b in items]) == doc["costs"][k]
            for k, items in phases.items()
        ),
        "Prague totals",
    )
    check(len(doc["transitions"]) == 21, "transitions")
    for j, t in enumerate(doc["transitions"]):
        i = 24 + 2 * j
        check(
            t["link"] == prague_total([accepted[i][0]])
            and t["other"] == prague_total([accepted[i + 1][0]]),
            "handover",
        )
    history = verify(doc, frames, bills, initial)
    result = {
        "source": SOURCE,
        "build": BUILD,
        "summary": SUMMARY,
        "program": m.REV,
        "result": pin,
        "costs": {k: group(items) for k, items in phases.items()},
        "history": history,
        "publications": doc["publications"],
        "deployments": group(accepted[:14]),
        "afterSetup": group(accepted[24:]),
        "methods": {
            k: group([(r, b) for r, b in accepted if r["action"].endswith("." + k)])
            for k in sorted({r["action"].split(".")[-1] for r, b in accepted})
        },
        "endControls": {
            r["number"]: group([(r, b)]) for r, b in refused if r["number"] >= 97
        },
        "peak": {
            "gas": max(
                accepted, key=lambda pair: max(pair[1]["preRefund"], pair[1]["gasUsed"])
            )[0]["action"],
            "afterSetup": max(
                accepted[24:],
                key=lambda pair: max(pair[1]["preRefund"], pair[1]["gasUsed"]),
            )[0]["number"],
        },
    }
    dump(name, result)
    print(result["costs"], result["afterSetup"], result["deployments"], history[-1])


if __name__ == "__main__":
    audit(*sys.argv[1:])
