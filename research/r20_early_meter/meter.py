"""Conditional Amsterdam replay of the sealed direct V33 seven-frame history."""

import json
import os
import shutil
from pathlib import Path
from time import perf_counter

from eth_abi import encode
from eth_hash.auto import keccak

from research.r20_large_meter.evidence import ENVELOPE, SCHEMA, hx, read
from research.r20_large_meter.meter import (
    BLOCK,
    LIMIT,
    NAMES,
    ROOT,
    USERS,
    check,
    m,
    priority,
    validate,
)
from research.r20_progress_meter.evidence import arguments
from research.r20_progress_meter.meter import replacement
from research.r20_progress_meter.source import CLOCK, SLOTS, checked

BUILD = "c9f45e80eb0b2e892f415352d4d7e87583da28c473d0fbdbf6e3e40cc153e112"
SUMMARY = "b070cf09209cad311f4ba1c8a4ca3f061bf7a1dd3b05afe043c5b0c5e75d719a"
SOURCE = "f89d421582cec3d8f42e8c9fa61a4cec17d384721f77598ff4e361da1b361690"
BOOT = "047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83"
OUT = ROOT / "meter33-first"
FALLBACK = os.getenv("R20_EARLY_FALLBACK")
DESTINATIONS = [(OUT, 21.55)]
if FALLBACK:
    DESTINATIONS.append((Path(FALLBACK).resolve(), 8))


def target(size):
    used = sum(
        p.stat().st_size
        for folder, _ in DESTINATIONS
        for p in folder.rglob("*")
        if p.is_file()
    )
    check(used + size <= 10 * 2**20, "output size")
    for base, floor in DESTINATIONS:
        if (
            base.resolve() == base
            and shutil.disk_usage(base.parent).free - size > floor * 2**30
        ):
            return base
    raise ValueError("reserve")


def dump(name, data):
    raw = (json.dumps(data, sort_keys=True) + "\n").encode()
    base = target(len(raw))
    base.mkdir(parents=True, exist_ok=True)
    path = base / name
    check(path.resolve().parent == base, "output")
    with path.open("xb") as f:
        f.write(raw)
    print(path, m.digest(raw), len(raw), flush=True)


def inputs():
    base = ROOT / "direct30"
    spec = json.loads(checked(base / "s33", "build.json", BUILD))
    summary = json.loads(checked(base / "trial33", "summary.json", SUMMARY))
    folder = base / "trial33/reuse"
    doc = json.loads(checked(folder, "run.json", SOURCE))
    check(
        json.loads(
            (
                Path(__file__).resolve().parents[1] / "r20_catchup/early.json"
            ).read_bytes()
        )["256"]
        == BUILD,
        "manifest",
    )
    check(
        doc["version"] == spec["version"] == 33
        and spec["bootstrap"] == BOOT
        and spec["seats"] == 256
        and doc["profile"] == "reuse"
        and summary["build"] == spec,
        "profile",
    )
    check(
        doc["stops"] == summary["stops"] == [8]
        and summary["cases"]["reuse"]
        == dict(receipts=SOURCE, publications=doc["publications"], **doc["costs"]),
        "summary",
    )
    check(
        doc["runtime"] == {k: "0x" + spec["sizes"][k]["runtime"] for k in NAMES}
        and keccak(b"".join(m.raw(doc["runtime"][k]) for k in NAMES[:-1])).hex()
        == spec["modules"],
        "code",
    )
    rows = doc["receipts"]
    check(
        len(rows) == 80
        and sum(r["accepted"] for r in rows) == 67
        and [s["slot"] for s in doc["frontiers"]] == list(SLOTS),
        "trace",
    )
    gap = []
    nonce = [0] * len(USERS)
    clock = CLOCK
    frames = []
    for i, r in enumerate(rows):
        actor = r["seat"]
        new = i < len(NAMES)
        check(
            r["sender"] == USERS[actor]
            and actor in range(3)
            and r["nonce"] == nonce[actor]
            and (actor == 0) == new == (r["contract"] is not None),
            "actor",
        )
        nonce[actor] += 1
        check(
            r["accepted"] == (r["refused"] is None)
            and r["preview"] == (3 - actor if r["accepted"] and not new else None),
            "receipt",
        )
        fn = r["action"].split(".")[-1]
        # The clock jumps before the first rejected ordinary advance at the endpoint.
        if (fn == "handover" and r["accepted"]) or fn == "advance":
            slot = SLOTS[len(gap)]
            gap.append(i + len(gap) + 1)
            check(
                0 <= r["timestamp"] - (CLOCK + (slot + 22) * 300 + 60) <= 2,
                "native time",
            )
        n = i + len(gap) + 1
        check(
            n == r["number"]
            and r["timestamp"] >= clock
            and r["dataFile"] == f"{n}.bin",
            "block order",
        )
        clock = r["timestamp"]
        body = checked(folder, r["dataFile"], r["sha256"])
        check(
            len(body) == r["size"] <= 125000
            and len(body) - body.count(0) == r["nonzero"]
            and hx(keccak(body)) == r["calldata"]
            and 0 < r["gas"] <= LIMIT,
            "payload",
        )
        if new:
            name = NAMES[i]
            specrow = spec["sizes"][name]
            size = specrow["sizes"][0]
            check(
                r["action"] == name + ".constructor"
                and r["accepted"]
                and not r["to"]
                and r["returnHash"] == doc["runtime"][name]
                and len(body) == size + (2016 if i == 13 else 0)
                and keccak(body[:size]).hex() == specrow["creation"],
                "constructor",
            )
        else:
            check(r["to"] == rows[13]["contract"] and fn != "prepare", "controller")
            args = arguments(fn, body)
            if fn in ("handover", "advance", "catchUp"):
                (link,), _, memo, start, stop = read(ENVELOPE, args[0])
                check(
                    (memo, start, stop) == (b"", 0, 7) and len(link[-1]) == 7,
                    "direct seven-frame branch",
                )
        frames.append((r, body))
    check(
        len(gap) == 22
        and rows[-2]["gas"] == 9690569
        and rows[-2]["number"] == 101
        and frames[-2][1] == frames[-1][1],
        "terminal sequence",
    )
    boot, initial, *helpers = read(SCHEMA, frames[13][1][-2016:])
    check(
        boot.hex() == BOOT
        and boot == keccak(encode([SCHEMA[1]], [initial]))
        and helpers == [r["contract"] for r in rows[:3]],
        "bootstrap",
    )
    return doc, frames, gap, initial


def replay():
    priority()
    start = perf_counter()
    _, frames, gaps, _ = inputs()
    target(2**20)
    check(
        all(
            not (p / name).exists()
            for p, _ in DESTINATIONS
            for name in ("result.json", "failed.json")
        ),
        "fresh",
    )
    meter = m.Meter(m.ams, chain=31337, block_limit=BLOCK)
    for user in USERS:
        meter.actor(m.raw(user))
    report = {
        "program": m.REV,
        "source": SOURCE,
        "build": BUILD,
        "summary": SUMMARY,
        "chain": 31337,
        "blockLimit": BLOCK,
        "empty": gaps,
        "calls": meter.bills,
        "witnesses": [],
    }
    print("verified", SOURCE, BUILD, flush=True)
    for r, data in frames:
        meter.counter += int(meter.counter + 1 in gaps)
        n = r["number"]
        check(meter.counter + 1 == n, "clock")
        args = {
            "to": m.raw(r["to"]) if r["to"] else None,
            "timestamp": r["timestamp"],
            "revert": r["refused"],
            "gas_limit": LIMIT,
        }
        try:
            if n == 101:
                alt = meter.run(
                    r["action"],
                    m.raw(USERS[r["preview"]]),
                    data,
                    preview=True,
                    **dict(args, timestamp=r["timestamp"] + 300),
                ).bill
                report["standby"] = alt
            res = meter.run(r["action"], m.raw(r["sender"]), data, **args)
            validate(r, res.bill)
            if n == 101:
                replacement(r, alt, res.bill)
            logs = [
                [hx(x.address), [hx(t) for t in x.topics], hx(x.data)] for x in res.logs
            ]
            report["witnesses"].append(
                {
                    "number": n,
                    "logs": logs,
                    "output": None if r["contract"] else hx(res.data),
                }
            )
        except Exception as exc:
            report["failure"] = {
                "number": n,
                "input": r["calldata"],
                "reason": str(exc),
                "limit": LIMIT,
            }
            dump("failed.json", report)
            raise
    dump("result.json", report)
    print(round(perf_counter() - start, 2), "seconds", flush=True)


if __name__ == "__main__":
    replay()
