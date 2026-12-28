"""Match a complete V35 result against sealed Prague calls and reconstructed evidence."""

import json
import sys
from collections import Counter

from research.r20_catchup_meter.review import prague_total
from research.r20_frames_meter.audit import RACE, controls
from research.r20_large_meter.compare import group
from research.r20_large_meter.meter import BLOCK, check, m, priority, validate
from research.r20_modules_meter.audit import witness
from research.r20_progress_meter.meter import replacement

from .evidence import history, storage
from .meter import keys, save
from .source import CASES, OUT, checked, inputs


def breakdown(items):
    result = group(items)
    r, b = max(items, key=lambda pair: pair[1]["gasUsed"])
    result.update(
        change=result["amsterdam"] - result["prague"],
        peakAction=r["action"], peakBlock=r["number"],
        floorCount=sum(b["gasUsed"] == b["calldataFloor"] for _, b in items),
        floor=sum(b["calldataFloor"] for _, b in items),
        execution=sum(b["executionBeforeFloor"] for _, b in items),
    )
    check(result["amsterdam"] == result["execution"] + result["stateGas"]
          - result["refund"] + result["floorUplift"], "charges")
    return result


def controls_by_position(frames, checks):
    # The V34 independent mutation decoder indexes its 21 closing calls from
    # block 118. Larger enrollment adds 24 blocks before this same sequence.
    # Only these positional labels are shifted for this decoder. The receipt,
    # execution and storage audits all use the actual unmodified block heights.
    tail = frames[-len(RACE):]
    first = tail[0][0]["number"]
    check(first in (118, 142) and [r["number"] for r, _ in tail] ==
          list(range(first, first + len(RACE))), "race bounds")
    local = [(dict(r, number=118+i), data) for i, (r, data) in enumerate(tail)]
    return controls(local, checks)


def audit(label, pin):
    priority()
    case, doc, frames, gaps, initial = inputs(label)
    saved = json.loads(checked(OUT, label + ".result.json", pin))
    check(
        saved["program"] == m.REV and saved["chain"] == 31337 and saved["blockLimit"] == BLOCK
        and saved["source"] == case.source and saved["build"] == case.compiled
        and saved["summary"] == case.summary and saved["empty"] == gaps
        and saved["slots"] == {k:m.hx(v) for k,v in keys(case, doc, frames).items()},
        "profile",
    )
    pairs, accepted, refused = {}, [], []
    for (row, _), bill, raw in zip(frames, saved["calls"], saved["witnesses"], strict=True):
        validate(row, bill)
        witness(row, raw, bill)
        pairs[row["number"]] = row, bill
        (accepted if row["accepted"] else refused).append((row, bill))
    race = doc["profile"] == "race"
    probes = [r["number"] for r,b in accepted
              if r["action"] == "R20Medium.publishFix" or r == accepted[-1][0]]
    for n, alt in zip(probes, saved["standby"], strict=True):
        check(n == alt["number"], "preview ID")
        r, b = pairs[n]
        replacement(r, alt["bill"], b)
    counts = Counter(r["refused"] for r, b in refused)
    common = {"MissingPage()": 2, "MissingAuthority()": 1, "InvalidWeights()": 2, "BadWitness()": 1}
    check(counts == dict(common, **(
        {"AlreadyInstalled()": 3, "WrongRoster()": 2, "WrongState()": 1, "BadSequence()": 14}
        if race else {"AlreadyInstalled()": 2, "WrongRoster()": 1, "WrongAncestor()": 1, "BadSequence()": 3}
    )), "dispositions")
    checks = history(case, doc, frames, initial, saved["calls"])
    storage(saved, doc, checks, initial)
    for segment in checks:
        for tag in segment["marks"]:
            check(pairs[tag["number"]][1]["newSlots"] == 1, "one progress slot")
    width = len(doc["stops"])
    start = 16 + case.seats // 32
    last = width + int(race)
    parts = {
        "initial": accepted[:start],
        "handovers": accepted[start:-last],
        "final": accepted[-last:],
        "success": accepted,
        "refusals": refused,
    }
    check(all(prague_total([r for r,b in items]) == doc["costs"][name]
              for name, items in parts.items()), "Prague totals")
    check(len(doc["transitions"]) == 21, "transitions")
    for i, old in enumerate(doc["transitions"]):
        lo = start + i * (width + 1)
        check(old["link"] == prague_total([r for r,b in accepted[lo:lo+width]])
              and old["other"] == prague_total([accepted[lo+width][0]]), "day totals")
    terminal = frames[-2][0]["number"]
    parts.update(
        deployment=accepted[:14], enrollment=accepted[14:start],
        afterSetup=accepted[start:], delivery=[pairs[terminal]],
        duplicate=[pairs[terminal+1]], allCalls=list(pairs.values()),
    )
    if width > 1:
        parts.update(
            preparations=[pairs[m["number"]] for c in checks for m in c["marks"]],
            continuations=[pairs[c["finish"]] for c in checks],
        )
    report = dict(
        case=label, seats=case.seats, stops=doc["stops"], program=m.REV,
        build=case.compiled, summary=case.summary, artifact=case.artifact, source=case.source,
        bootstrap=case.bootstrap, result=pin, checks=checks, publications=doc["publications"],
        counts=counts, probes=probes,
        costs={key:breakdown(rows) for key,rows in parts.items()},
        methods={name:breakdown([(r,b) for r,b in accepted if r["action"] == name])
                 for name in sorted({r["action"] for r,b in accepted})},
        refused={k:breakdown([(r,b) for r,b in refused if r["refused"] == k]) for k in sorted(counts)},
    )
    if race:
        report["race"] = controls_by_position(frames, checks)
        report["raceCosts"] = {name:breakdown([pair]) for name, pair in
                               zip(RACE, list(pairs.values())[-len(RACE):], strict=True)}
    for k,v in report["costs"].items():
        print(k, v["count"], v["prague"], v["amsterdam"], v["amsterdamPeak"],
              v["bytes"], v["headroom"], v["peakAction"])
    print(label, save(label + ".audit.json", report))


if __name__ == "__main__":
    label, pin = sys.argv[1:]
    check(label in CASES, "name")
    audit(label, pin)
