"""Recheck a pinned local outcome and summarize exact calls, including failed controls."""

import json
import sys
from collections import Counter

from .evidence import reconstruct
from .meter import BLOCK, LIMIT, OUT, USERS, check, dump, m, priority, source, validate


def group(pairs):
    pragma, bills = zip(*pairs, strict=True)
    peak = max(max(b["preRefund"], b["gasUsed"]) for b in bills)
    return {
        "count": len(pairs),
        "bytes": sum(r["size"] for r in pragma),
        "peakBytes": max(r["size"] for r in pragma),
        "prague": sum(r["gas"] for r in pragma),
        "praguePeak": max(r["gas"] for r in pragma),
        "amsterdam": sum(b["gasUsed"] for b in bills),
        "amsterdamPeak": max(b["gasUsed"] for b in bills),
        "amsterdamPreRefund": sum(b["preRefund"] for b in bills),
        "amsterdamPreRefundPeak": max(b["preRefund"] for b in bills),
        "refund": sum(b["refund"] for b in bills),
        "floorUplift": sum(b["gasUsed"] - b["preRefund"] + b["refund"] for b in bills),
        "stateGas": sum(b["stateGas"] for b in bills),
        "headroom": LIMIT - peak,
    }


def projection(case, folder, pin):
    origin, report, frames = source(case)
    target = OUT / folder
    check(target.resolve().parent == OUT, "output path")
    doc = json.loads(m.read(target / "result.json", pin))
    check(
        doc["program"] == m.REV
        and doc["source"] == origin
        and doc["chain"] == 31337
        and doc["blockLimit"] == BLOCK,
        "meter pin",
    )
    success = []
    failed = []
    lookup = {}
    aggregates = {}
    bills = doc["calls"]
    for (r, _), b in zip(frames, bills, strict=True):
        validate(r, b)
        check(
            json.loads((target / f"{r['number']}.json").read_bytes()) == b, "bill file"
        )
        check(
            b["stateGas"] == b["calculatedAmsterdamStateGas"] == 1530 * b["stateBytes"]
            and b["gasUsed"] == max(b["preRefund"] - b["refund"], b["calldataFloor"]),
            "settlement",
        )
        check(b["create"] == (r["contract"] is not None), "creation")
        label = r["action"] if r["accepted"] else "refusals"
        a = aggregates.setdefault(label, {"count": 0, "bytes": 0, "gas": 0})
        a["count"] += 1
        a["bytes"] += r["size"]
        a["gas"] += r["gas"]
        if r["refused"]:
            check(
                r["returnHash"] == m.hx(m.keccak(m.keccak(r["refused"].encode())[:4])),
                "refusal selector",
            )
        (success if r["accepted"] else failed).append((r, b))
        lookup[r["number"]] = (r, b)
    check(aggregates == report["charges"], "Prague accounting")
    probes = []
    for record in doc["standby"]:
        n = record["number"]
        r, winner = lookup[n]
        b = record["bill"]
        check(
            r["accepted"]
            and not b["refused"]
            and not b["mockValueWei"]
            and b["origin"] == USERS[r["preview"]] != winner["origin"]
            and b["timestamp"] == winner["timestamp"] + 300,
            "probe",
        )
        check(
            all(
                winner[k] == b[k]
                for k in (
                    "to",
                    "name",
                    "inputKeccak",
                    "inputBytes",
                    "returnHash",
                    "logsKeccak",
                    "preRefund",
                    "gasUsed",
                    "gasLimit",
                    "stateGas",
                    "slotWrites",
                    "contracts",
                )
            ),
            "different standby bill",
        )
        probes.append(
            {
                "number": n,
                "action": r["action"],
                "preview": r["preview"],
                "winner": r["seat"],
                "gas": b["gasUsed"],
            }
        )
    check(
        [p["number"] for p in probes]
        == ([51, 53] if case == "genesis" else [27, 139, 140]),
        "expected failover probes",
    )
    evidence = reconstruct(case, report, frames, bills)
    summary = {
        "source": origin,
        "result": pin,
        "program": m.REV,
        "chain": 31337,
        "blockLimit": BLOCK,
        "callLimit": LIMIT,
        "accepted": group(success),
        "refused": group(failed),
        "successByAction": {},
        "refusedByError": {},
        "standby": probes,
        "evidence": evidence,
    }
    for action in sorted({r["action"].split(".")[-1] for r, b in success}):
        summary["successByAction"][action] = group(
            [(r, b) for r, b in success if r["action"].endswith("." + action)]
        )
    for error in sorted({r["refused"] for r, b in failed}):
        summary["refusedByError"][error] = group(
            [(r, b) for r, b in failed if r["refused"] == error]
        )
    if case == "split":
        check(
            Counter(r["refused"] for r, b in failed)
            == {
                "AlreadyInstalled()": 5,
                "MissingPage()": 2,
                "WrongRoster()": 2,
                "MissingAuthority()": 4,
                "BadRoster()": 2,
                "BadSequence()": 5,
                "InvalidWeights()": 6,
                "InvalidProof()": 2,
            },
            "controls",
        )
        legs = []
        for i, leg in enumerate(report["legs"]):
            end = evidence["windows"][-3 + 2 * i]["advance"]
            through = [pair for pair in success if pair[0]["number"] <= end]
            detail = {}
            for name, count in (("update", 3), ("inclusive", 5)):
                part = group(through[-count:])
                check(
                    part["count"] == leg[name]["count"]
                    and part["bytes"] == leg[name]["bytes"]
                    and part["prague"] == leg[name]["gas"],
                    "leg",
                )
                detail[name] = part
            legs.append({"from": leg["from"], "to": leg["to"], **detail})
        # The source's "deploy" bucket ends after registration and includes
        # five refusals. Keep this separate from accepted setup through install.
        phase = {}
        cursor = 0
        for label in ("deploy", "prefix"):
            stop = cursor + report[label]["count"]
            phase[label] = group(list(lookup.values())[cursor:stop])
            check(
                phase[label]["bytes"] == report[label]["bytes"]
                and phase[label]["prague"] == report[label]["gas"],
                "different source bucket",
            )
            cursor = stop
        summary.update(
            legs=legs,
            sourceBuckets=phase,
            setup=group(success[:24]),
            afterSetup=group(success[24:]),
        )
    return summary


def main(case, folder, pin, target):
    priority()
    summary = projection(case, folder, pin)
    check((OUT / target).resolve().parent == OUT, "comparison destination")
    print("comparison", dump(OUT / target, summary))
    for group_name in ("accepted", "refused", "afterSetup", "legs"):
        if group_name in summary:
            print(group_name, summary[group_name])


if __name__ == "__main__":
    main(*sys.argv[1:])
