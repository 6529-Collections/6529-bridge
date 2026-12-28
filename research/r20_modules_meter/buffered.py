"""Complete the exact same transcript in memory before selecting the permitted output volume."""

import json
import os
import shutil
import sys
from pathlib import Path
from time import perf_counter

from research.r20_large_meter.meter import BLOCK, validate

from .meter import CODE, LIMIT, OUT, PIN, USERS, check, inputs, m, priority

FALLBACK = Path(
    os.environ.get("R20_MODULES_FALLBACK", m.BASE / "meter31-replay1")
).resolve()
check(FALLBACK != OUT, "distinct fallback")


def reserve(root, n):
    check(root in (OUT, FALLBACK) and root.resolve() == root, "output root")
    free = shutil.disk_usage(root.parent).free
    floor, cap = (22.15, 25) if root == OUT else (19.8, 2)
    written = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    check(free - n > floor * 2**30 and written + n < cap * 2**20, "reserve")


def encode(doc):
    return (json.dumps(doc, sort_keys=True) + "\n").encode()


def write(root, path, data):
    check(path.resolve().is_relative_to(root), "destination")
    reserve(root, len(data))
    with path.open("xb") as f:
        f.write(data)
    return m.digest(data)


def run(name):
    priority()
    start = perf_counter()
    doc, frames, gaps = inputs()
    meter = m.Meter(m.ams, chain=31337, block_limit=BLOCK)
    for actor in USERS:
        meter.actor(m.raw(actor))
    files = {}
    witnesses = []
    standby = []
    for i, (r, data) in enumerate(frames):
        n = r["number"]
        meter.counter += int(meter.counter + 1 in gaps)
        check(n == meter.counter + 1, "sequence")
        args = {
            "to": m.raw(r["to"]) if r["to"] else None,
            "gas_limit": LIMIT,
            "timestamp": r["timestamp"],
            "revert": r["refused"],
        }
        if n == 123:
            check(r["action"] == "R20Medium.catchUp" and r["accepted"], "terminal")
            other = m.raw(USERS[r["preview"]])
            alt = meter.run(
                r["action"],
                other,
                data,
                preview=True,
                **dict(args, timestamp=r["timestamp"] + 300),
            ).bill
            standby.append(alt)
        result = meter.run(r["action"], m.raw(r["sender"]), data, **args)
        bill = result.bill
        validate(r, bill)
        if r["contract"]:
            check(
                bill["returnHash"] == doc["runtime"][r["action"].split(".")[0]],
                "runtime",
            )
        if n == 123:
            check(
                all(
                    alt[k] == bill[k]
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
        logs = [
            [m.hx(x.address), [m.hx(t) for t in x.topics], m.hx(x.data)]
            for x in result.logs
        ]
        witness = {
            "number": n,
            "logs": logs,
            "output": None if r["contract"] else m.hx(result.data),
        }
        witnesses.append(witness)
        key = f"{n}.json"
        files[key] = encode({"bill": bill, **witness})
        if i < 54:
            check(files[key] == (OUT / "jump" / key).read_bytes(), "diverged prefix")
        if i == 53:
            print("54 identical numbered receipts", flush=True)
    check(len(files) == 102, "incomplete")
    files["result.json"] = encode(
        {
            "program": m.REV,
            "source": PIN,
            "build": CODE,
            "chain": 31337,
            "blockLimit": BLOCK,
            "empty": gaps,
            "calls": meter.bills,
            "witnesses": witnesses,
            "standby": standby,
        }
    )
    size = sum(len(d) for d in files.values())
    root = (
        OUT
        if shutil.disk_usage(OUT.parent).free - size > 22.15 * 2**30 + 2**20
        else FALLBACK
    )
    reserve(root, size)
    target = root / name
    check(target.resolve().parent == root and not target.exists(), "fresh output")
    target.mkdir(parents=True)
    for key, data in files.items():
        write(root, target / key, data)
    print(
        "complete",
        target,
        m.digest(files["result.json"]),
        size,
        round(perf_counter() - start, 2),
        "seconds",
        flush=True,
    )


if __name__ == "__main__":
    run(*sys.argv[1:])
