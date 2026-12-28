"""Meter the isolated V35 histories with the original 16M offline interpreter."""

import json
import shutil
import sys
from time import perf_counter

from eth_hash.auto import keccak

from research.r20_large_meter.evidence import ENVELOPE, read, word
from research.r20_large_meter.meter import BLOCK, LIMIT, USERS, check, m, priority, validate
from research.r20_progress_meter.evidence import arguments
from research.r20_progress_meter.meter import replacement
from research.r20_progress_meter.slots import layout, snapshot

from .source import OUT, inputs


def reserve(n):
    check(OUT == OUT.resolve() and OUT.is_dir(), "isolated output")
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    check(size + n < 90 * 2**20 and shutil.disk_usage(OUT).free - n > 14 * 2**30, "disk")


def save(name, value):
    path = OUT / name
    check(path.resolve().parent == OUT, "destination")
    encoded = (json.dumps(value, sort_keys=True) + "\n").encode()
    reserve(len(encoded))
    with path.open("xb") as f:
        f.write(encoded)
    return m.digest(encoded)


def packet(r, data):
    return read(ENVELOPE, arguments(r["action"].split(".")[-1], data)[0])


def keys(case, doc, frames):
    slots = layout(case, doc["runtime"]["R20Medium"])
    row, data = frames[-2]
    (link,), weights, memo, start, end = packet(row, data)
    state = link[0][1]
    day = 20746 + state[2] // 288
    result = {k: word(slots[k]) for k in ("lastHeight", "supportedSlot", "accepted", "published")}
    result["authority"] = keccak(word(day) + word(slots["authorized"]))
    if start:
        scope = keccak(
            word(int(row["to"], 16)) + m.raw(case.bootstrap) + word(35)
            + m.raw(doc["frontiers"][-2]["root"]) + word(6024 + 22)
            + word(day) + state[11] + keccak(weights) + link[2]
        )
        for stop in doc["stops"][:-1]:
            result["tag" + str(stop)] = keccak(word(stop) + keccak(scope + word(slots["progress"])))
    for p in doc["publications"]:
        result[str(p["to"])] = keccak(m.raw(p["root"]) + word(slots["observation"]))
    return result


def replay(label):
    priority()
    begin = perf_counter()
    case, doc, frames, gaps, _ = inputs(label)
    reserve(4 * 2**20)
    check(not any((OUT / f"{label}.{suffix}.json").exists() for suffix in ("result", "failed")), "fresh")
    engine = m.Meter(m.ams, chain=31337, block_limit=BLOCK)
    for actor in USERS:
        engine.actor(m.raw(actor))
    slots = keys(case, doc, frames)
    report = dict(program=m.REV, source=case.source, build=case.compiled, summary=case.summary,
                  chain=31337, blockLimit=BLOCK, empty=gaps, calls=engine.bills,
                  slots={k:m.hx(v) for k,v in slots.items()}, state={}, standby=[], witnesses=[])
    print("verified", label, case.source, case.compiled, len(frames), flush=True)
    for row, body in frames:
        n = row["number"]
        engine.counter += int(engine.counter + 1 in gaps)
        check(n == engine.counter + 1, "journal")
        args = dict(to=m.raw(row["to"]) if row["to"] else None, gas_limit=LIMIT,
                    timestamp=row["timestamp"], revert=row["refused"])
        who, action = row["sender"], row["action"]
        probe = row["accepted"] and (n == frames[-2][0]["number"] or action == "R20Medium.publishFix")
        stage = "invoke"
        try:
            if n == gaps[-1] + 1:
                report["state"]["before"] = snapshot(engine, row["to"], slots)
            if probe:
                stage = "discarded preview"
                alt = engine.run(action, m.raw(USERS[row["preview"]]), body, preview=True,
                                 **dict(args, timestamp=row["timestamp"] + 300))
                report["standby"].append(dict(number=n, bill=alt.bill))
            stage = "invoke"
            result = engine.run(action, m.raw(who), body, **args)
            stage = "compare"
            validate(row, result.bill)
            if probe:
                replacement(row, alt.bill, result.bill)
            if n > gaps[-1]:
                report["state"][str(n)] = snapshot(engine, row["to"], slots)
            logs = [[m.hx(x.address), [m.hx(t) for t in x.topics], m.hx(x.data)] for x in result.logs]
            report["witnesses"].append(dict(number=n, logs=logs,
                                            output=None if row["contract"] else m.hx(result.data)))
        except Exception as exc:
            report["failure"] = dict(number=n, stage=stage, error=repr(exc), action=action,
                                     limit=LIMIT, input=row["calldata"], pragueGas=row["gas"])
            print("stopped", label, save(label + ".failed.json", report), flush=True)
            raise
    check(len(report["standby"]) == 1 + int(doc["profile"] == "race")
          and len(engine.bills) == len(frames), "coverage")
    print("complete", label, save(label + ".result.json", report), round(perf_counter()-begin, 2), flush=True)


if __name__ == "__main__":
    for name in sys.argv[1:]:
        replay(name)
