"""Replay one independently pinned V30 synthetic jump in the offline interpreter."""

import json
import shutil
import sys
from pathlib import Path
from time import perf_counter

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

SOURCE = ROOT / "direct30/trial1/reuse"
BUILD = ROOT / "direct30/build256/build.json"
COMPILED = Path(__file__).resolve().parents[1] / "r20_catchup/compiled.json"
OUT = ROOT / "meter30-first"
PIN = "c259bb0851aec9b7def12db92c5f0ac9c470f82aea625214cc815bc924a21a83"
CODE = "2562c14df9d0fc84c95104f9e999c46f352b4a077971583c275b5333531580f5"
ANCHOR = "047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83"


def dump(path, value):
    data = (json.dumps(value, sort_keys=True) + "\n").encode()
    check(OUT.resolve() == OUT and path.resolve().is_relative_to(OUT), "destination")
    check(
        sum(x.stat().st_size for x in OUT.rglob("*") if x.is_file()) + len(data)
        < 35 * 2**20
        and shutil.disk_usage(ROOT).free > 35 * 2**20,
        "space",
    )
    with path.open("xb") as f:
        f.write(data)
    return m.digest(data)


def inputs():
    check(SOURCE.resolve() == SOURCE and BUILD.resolve() == BUILD, "source")
    check(json.loads(COMPILED.read_bytes())["256"] == CODE, "unrecognized build")
    spec = json.loads(m.read(BUILD, CODE))
    check(
        spec["version"] == 30 and spec["seats"] == 256 and spec["bootstrap"] == ANCHOR,
        "different profile",
    )
    doc = json.loads(m.read(SOURCE / "run.json", PIN))
    check(
        doc["version"] == 30 and doc["profile"] == "reuse" and doc["stops"] == [4, 8],
        "mode",
    )
    check(
        len(doc["receipts"]) == 102
        and len(doc["frontiers"]) == 22
        and len(doc["transitions"]) == 21
        and len(doc["publications"]) == 1,
        "shape",
    )
    check(
        doc["runtime"]
        == {name: "0x" + spec["sizes"][name]["runtime"] for name in NAMES},
        "runtime manifest",
    )
    frames = []
    n = 0
    previous = 1792454400
    nonces = [0] * 3
    jumps = []
    for i, row in enumerate(doc["receipts"]):
        init = i < len(NAMES)
        seat = row["seat"]
        check(
            seat in range(3)
            and row["sender"] == USERS[seat]
            and row["nonce"] == nonces[seat],
            "origin",
        )
        nonces[seat] += 1
        check(
            row["accepted"] == (row["refused"] is None)
            and init == (seat == 0) == (row["contract"] is not None),
            "receipt",
        )
        check(
            row["preview"] == (3 - seat if row["accepted"] and not init else None),
            "replacement",
        )
        if row["action"] == "R20Medium.prepare":
            slot = doc["frontiers"][len(jumps)]["slot"]
            check(
                0 <= row["timestamp"] - (1792454400 + 300 * (slot + 23) + 60) <= 2,
                "clock jump",
            )
            n += 1
            jumps.append(n)
        n += 1
        check(
            row["timestamp"] >= previous
            and row["number"] == n
            and row["dataFile"] == f"{n}.bin",
            "sequence",
        )
        previous = row["timestamp"]
        data = m.read(SOURCE / f"{n}.bin", row["sha256"])
        check(
            len(data) == row["size"] <= 125000
            and len(data) - data.count(0) == row["nonzero"]
            and m.hx(m.keccak(data)) == row["calldata"]
            and 0 < row["gas"] <= LIMIT,
            "payload",
        )
        if init:
            module = NAMES[i]
            unit = spec["sizes"][module]
            length = unit["sizes"][0]
            check(
                row["accepted"]
                and row["action"] == module + ".constructor"
                and not row["to"]
                and row["returnHash"] == doc["runtime"][module],
                "deployment",
            )
            check(
                len(data) == length + (2016 if module == "R20Medium" else 0)
                and m.keccak(data[:length]).hex() == unit["creation"],
                "init code",
            )
        else:
            check(
                row["to"] == doc["receipts"][13]["contract"]
                and row["action"].startswith("R20Medium."),
                "destination",
            )
        frames.append((row, data))
    check(len(jumps) == 22 and n == 124, "gaps")
    return doc, frames, jumps


def replay(name):
    priority()
    t0 = perf_counter()
    doc, frames, gaps = inputs()
    target = OUT / name
    check(target.resolve().parent == OUT and not target.exists(), "fresh output")
    target.mkdir(parents=True)
    engine = m.Meter(m.ams, chain=31337, block_limit=BLOCK)
    for addr in USERS:
        engine.actor(m.raw(addr))
    witnesses = []
    standby = []
    print("verified", PIN, CODE, flush=True)
    for r, body in frames:
        n = r["number"]
        engine.counter += int(engine.counter + 1 in gaps)
        check(n == engine.counter + 1, "clock")
        args = {
            "to": m.raw(r["to"]) if r["to"] else None,
            "gas_limit": LIMIT,
            "timestamp": r["timestamp"],
            "revert": r["refused"],
        }
        start = perf_counter()
        try:
            if n == 123:
                check(r["action"] == "R20Medium.catchUp" and r["accepted"], "terminal")
                actor = m.raw(USERS[r["preview"]])
                alt = engine.run(
                    r["action"],
                    actor,
                    body,
                    preview=True,
                    **dict(args, timestamp=r["timestamp"] + 300),
                ).bill
                standby.append(alt)
            result = engine.run(r["action"], m.raw(r["sender"]), body, **args)
            bill = result.bill
            validate(r, bill)
            if r["contract"]:
                check(
                    bill["returnHash"] == doc["runtime"][r["action"].split(".")[0]],
                    "code",
                )
            if n == 123:
                check(
                    all(
                        bill[k] == alt[k]
                        for k in (
                            "inputKeccak",
                            "logsKeccak",
                            "returnHash",
                            "slotWrites",
                            "contracts",
                            "gasUsed",
                            "preRefund",
                        )
                    ),
                    "replacement",
                )
            events = [
                [m.hx(log.address), [m.hx(t) for t in log.topics], m.hx(log.data)]
                for log in result.logs
            ]
            witness = {
                "number": n,
                "logs": events,
                "output": None if r["contract"] else m.hx(result.data),
            }
            witnesses.append(witness)
            dump(target / f"{n}.json", {"bill": bill, **witness})
        except Exception as exc:
            dump(
                target / "failed.json",
                {
                    "reason": str(exc),
                    "source": PIN,
                    "call": r["calldata"],
                    "number": n,
                    "limit": LIMIT,
                },
            )
            raise
        print(n, round(perf_counter() - start, 2), "sec", flush=True)
    result = {
        "program": m.REV,
        "source": PIN,
        "build": CODE,
        "chain": 31337,
        "blockLimit": BLOCK,
        "empty": gaps,
        "calls": engine.bills,
        "witnesses": witnesses,
        "standby": standby,
    }
    print(
        "complete",
        dump(target / "result.json", result),
        round(perf_counter() - t0, 2),
        "sec",
        flush=True,
    )


if __name__ == "__main__":
    replay(*sys.argv[1:])
