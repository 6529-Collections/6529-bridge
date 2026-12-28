"""Replay a single pinned synthetic race in the conditional Amsterdam interpreter."""

import json
import shutil
import sys
from time import perf_counter

from research.r20_large_meter.meter import (
    BLOCK,
    LIMIT,
    USERS,
    check,
    m,
    priority,
    validate,
)

from .slots import keys, snapshot
from .source import OUT, inputs

SAME = (
    "name",
    "inputBytes",
    "inputKeccak",
    "to",
    "gasLimit",
    "gasUsed",
    "preRefund",
    "logsKeccak",
    "returnHash",
    "slotWrites",
    "contracts",
    "refused",
)


def reserve(n):
    check(OUT.resolve() == OUT, "output")
    used = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    check(
        used + n <= 15 * 2**20
        and shutil.disk_usage(OUT.parent).free - n > 21.55 * 2**30,
        "storage reserve",
    )


def dump(path, data):
    encoded = (json.dumps(data, sort_keys=True) + "\n").encode()
    check(path.resolve().is_relative_to(OUT) and path == path.resolve(), "destination")
    reserve(len(encoded))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(encoded)
    return m.digest(encoded)


def replacement(row, standby, bill):
    check(
        row["preview"] != row["seat"]
        and standby["origin"] == USERS[row["preview"]]
        and standby["timestamp"] == row["timestamp"] + 300
        and all(standby[k] == bill[k] for k in SAME),
        "standby",
    )


def replay(label):
    priority()
    start = perf_counter()
    case, doc, frames, gaps, _ = inputs(label)
    reserve(2**20)
    target = OUT / label
    check(not target.exists(), "fresh output")
    meter = m.Meter(m.ams, chain=31337, block_limit=BLOCK)
    for u in USERS:
        meter.actor(m.raw(u))
    result = {
        "program": m.REV,
        "source": case.source,
        "build": case.compiled,
        "chain": 31337,
        "blockLimit": BLOCK,
        "empty": gaps,
        "calls": meter.bills,
        "witnesses": [],
        "standby": [],
    }
    final = next(
        r["number"]
        for r, _ in frames
        if r["accepted"] and r["action"] == "R20Medium.publishFix"
    )
    prep = max(
        r["number"]
        for r, _ in frames
        if r["accepted"] and r["action"] == "R20Medium.prepare"
    )
    slots = keys(case, doc, frames)
    result["slots"] = {k: m.hx(v) for k, v in slots.items()}
    result["state"] = {}
    print("checked", label, case.source, case.compiled, len(frames), flush=True)
    for row, data in frames:
        n = row["number"]
        meter.counter += int(meter.counter + 1 in gaps)
        check(n == meter.counter + 1, "block")
        args = {
            "to": m.raw(row["to"]) if row["to"] else None,
            "gas_limit": LIMIT,
            "timestamp": row["timestamp"],
            "revert": row["refused"],
        }
        probe = n >= final and row["accepted"]
        try:
            if n == prep:
                result["state"]["before"] = snapshot(meter, row["to"], slots)
            if probe:
                alt = meter.run(
                    row["action"],
                    m.raw(USERS[row["preview"]]),
                    data,
                    preview=True,
                    **dict(args, timestamp=row["timestamp"] + 300),
                ).bill
                result["standby"].append({"number": n, "bill": alt})
            answer = meter.run(row["action"], m.raw(row["sender"]), data, **args)
            validate(row, answer.bill)
            if n >= prep:
                result["state"][str(n)] = snapshot(meter, row["to"], slots)
            if probe:
                replacement(row, alt, answer.bill)
            logs = [
                [m.hx(x.address), [m.hx(t) for t in x.topics], m.hx(x.data)]
                for x in answer.logs
            ]
            result["witnesses"].append(
                {
                    "number": n,
                    "logs": logs,
                    "output": None if row["contract"] else m.hx(answer.data),
                }
            )
        except Exception as exc:
            result["failure"] = {
                "number": n,
                "error": str(exc),
                "limit": LIMIT,
                "input": row["calldata"],
            }
            print("stopped", target, dump(target / "failed.json", result), flush=True)
            raise
    check(len(result["standby"]) == 2 and len(meter.bills) == len(frames), "coverage")
    print(
        "complete",
        target,
        dump(target / "result.json", result),
        round(perf_counter() - start, 2),
        "seconds",
        flush=True,
    )


if __name__ == "__main__":
    replay(*sys.argv[1:])
