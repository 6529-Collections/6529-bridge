"""Compare complete V39 messages with and without persisted transaction-history subtrees."""

import argparse
import json
import statistics
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns as tick

from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20_early_input.test_prefix import clip
from research.r20_history_index import HistoryIndex
from research.r20_large_input import source
from research.r20_routine import budget
from tools.r19.shs_cost import hx

from .path import endpoint
from .request import V39, Checkpoint

PIN = "4eecfb0fd60aa8ff863761eda6bf25397c2c08fe8fcfd27497a083c6313a7a05"
CASES = (("direct", "reuse"), ("s", "every24"), ("s", "every48"), ("s", "idle"))


def read(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest, "wrong pinned artifact")
    return parse(data)


def original(base, pins, name, n):
    group, label = name
    root = base / (group + str(n))
    summary = read(root / "summary.json", pins[f"page39-run/{root.name}/summary.json"])
    path = root / label
    result = read(path / "run.json", summary["cases"][label]["receipts"])
    check(result["version"] == 39 and result["stops"] == [8], "wrong V39 route")
    for receipt in result["receipts"]:
        method = receipt["action"].removeprefix("R20Medium.")
        if not receipt["accepted"] or method not in (
            "handover",
            "publishFix",
            "catchUp",
            "advance",
        ):
            continue
        check(receipt["dataFile"] == str(receipt["number"]) + ".bin", "file reference")
        raw = (path / receipt["dataFile"]).read_bytes()
        check(
            len(raw) == receipt["size"]
            and sha256(raw).hexdigest() == receipt["sha256"]
            and hx(keccak(raw)) == receipt["calldata"],
            "recorded message",
        )
        yield method, receipt, raw


def elapsed(start):
    return (tick() - start) // 1000


def summary(values):
    return {
        "count": len(values),
        "medianUs": statistics.median(values),
        "maxUs": max(values),
        "sumUs": sum(values),
    }


def restart(file, loaded, count):
    return HistoryIndex.load(
        file,
        source.CLOCK,
        loaded.initial,
        loaded.pin,
        count=count,
        end_root=endpoint(loaded, count),
        accumulator=loaded.frames[count - 1][1][15],
    )


def measure(loaded, n, build, base, pins, name, dest):
    group, label = name
    index = HistoryIndex(source.CLOCK, loaded.initial, loaded.pin)
    result = []
    expected = iter(original(base, pins, name, n))
    latest = cursor = 0
    size = reload_us = 0
    chain = sha256()
    seq = [(q, "handover") for q in range(264, 5449, 288)]
    if group == "direct":
        seq.extend([(5736, "handover"), (6024, "handover"), (6064, "catchUp")])
    else:
        from research.r20_routine_input.report import schedules

        seq.append((5448, "publishFix"))
        for slot in schedules()[label]:
            how = "handover" if label == "idle" else "advance"
            if label == "idle" and slot == 6064:
                how = "catchUp"
            seq.append((slot, how))
    for slot, method in seq:
        action, receipt, payload = next(expected)
        check(action == method, "unsupported request order")
        through = slot + 22
        view = clip(loaded, through)
        start = tick()
        index.extend(view.frames[index.count : slot])
        extend_us = elapsed(start)
        args = {
            "frontier": Checkpoint(cursor, endpoint(view, cursor)),
            "published": Checkpoint(latest, endpoint(view, latest)),
            "selected": Checkpoint(slot, endpoint(view, slot)),
            "through": through,
            "operation": method,
        }
        results = {}
        for token, ix in (
            [("full", None), ("indexed", index)]
            if len(result) % 2
            else [("indexed", index), ("full", None)]
        ):
            start = tick()
            msg = build.build(view, index=ix, **args)
            results[token] = elapsed(start)
            check(
                msg.data == payload
                and msg.height == slot
                and (method == "publishFix" or msg.terminal == through),
                "request differs from published bytes",
            )
        chain.update(keccak(msg.data))
        result.append(
            {
                "old": cursor,
                "slot": slot,
                "published": latest,
                "operation": method,
                "through": through,
                "payloadBytes": len(payload),
                "transaction": receipt["calldata"],
                "extendUs": extend_us,
                "indexedUs": results["indexed"],
                "fullUs": results["full"],
            }
        )
        if slot == 5448 and method == "handover":
            where = dest / (label + ".index")
            index.save(where)
            size = where.stat().st_size
            start = tick()
            index = restart(where, view, slot)
            reload_us = elapsed(start)
            check(index.count == slot, "lost prefix at restart")
        cursor = slot
        if method != "handover":
            latest = slot
    check(
        next(expected, None) is None and latest == 6064 and reload_us > 0,
        "incomplete route",
    )
    return {
        "chain": chain.hexdigest(),
        "indexBytes": size,
        "restoreUs": reload_us,
        "summary": {
            key: summary([r[key] for r in result])
            for key in ("indexedUs", "fullUs", "extendUs")
        },
        "calls": result,
    }


def main(directory, base, dest, n):
    pins = read(base / "evidence-pins.json", PIN)
    build = V39(base / f"c{n}", n)
    budget.fresh(dest, [directory, base])
    start = tick()
    loaded = source.load(directory)
    cold = elapsed(start)
    check(loaded.pin.hex() == build.spec["bootstrap"], "wrong large archive")
    print(n, "archive", cold, "us", flush=True)
    data = {
        "seats": n,
        "pin": hx(loaded.pin),
        "evidence": PIN,
        "loadUs": cold,
        "results": {},
    }
    for case in CASES:
        stats = measure(loaded, n, build, base, pins, case, dest)
        print(case, stats["summary"], flush=True)
        data["results"][case[1]] = stats
        budget.space(dest)
    encoded = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()
    with (dest / "report.json").open("xb") as f:
        f.write(encoded)
    print(sha256(encoded).hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("base", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("seats", type=int, choices=(256, 1024))
    args = p.parse_args()
    main(args.directory.resolve(), args.base.resolve(), args.dest.resolve(), args.seats)
