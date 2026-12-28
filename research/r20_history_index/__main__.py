"""Measure exact indexed and rebuilding witnesses on two sealed offline histories."""

import argparse
import gc
import json
import platform
import shutil
import sys
import tracemalloc
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from reader.codec import check
from research.r20_compact.source import history
from research.r20_small39.replay import load

from .checks import endpoints, tests
from .index import HistoryIndex


def timed(fn):
    start = perf_counter_ns()
    result = fn()
    return result, perf_counter_ns() - start


def memory(fn):
    # Separate allocation runs keep tracemalloc out of the timing samples.
    gc.collect()
    tracemalloc.start()
    try:
        result = fn()
        live, peak = tracemalloc.get_traced_memory()
        del result
        return {"retainedBytes": live, "peakBytes": peak}
    finally:
        tracemalloc.stop()


def stats(samples):
    return {
        "count": len(samples),
        "p50Ns": int(median(samples)),
        "maxNs": max(samples),
        "sumNs": sum(samples),
    }


def measure(folder, name, work):
    work.mkdir()
    src = load(folder / name, name)
    args = (src.clock, src.initial, src.pin)
    frames = src.frames
    end = len(frames)

    def build():
        index = HistoryIndex(*args)
        index.extend(iter(frames))
        return index

    ix, cold = timed(build)
    file = work / "full.bin"
    ix.save(file)
    bounds = endpoints(src, 0, end)
    del bounds["old_root"]
    restored, reload_ns = timed(
        lambda: HistoryIndex.load(file, *args, count=end, **bounds)
    )
    check(restored.count == end, "wrong recovered count")
    # Sequential four-hour intervals in the last signed days, plus one long catch-up.
    links = [(i - 48, i) for i in range(5496, end - 22, 48)]
    links.append((0, links[-1][1]))
    targets = [(a, e, endpoints(src, a, e)) for a, e in links]
    rebuild = []
    warm = []
    digest = sha256()
    reference = []
    for old, target, _ in targets:
        proof, elapsed = timed(lambda a=old, b=target: history(frames, a, b))
        reference.append(proof)
        rebuild.append(elapsed)
        digest.update(proof)
    for _ in range(40):
        for (old, target, pins), expected in zip(targets, reference, strict=True):
            proof, elapsed = timed(
                lambda a=old, b=target, p=pins: ix.history(a, b, **p)
            )
            warm.append(elapsed)
            check(proof == expected, "wire comparison")
    old, target, pins = targets[-1]
    check(restored.history(old, target, **pins) == reference[-1], "restored catch-up")
    return {
        "frames": end,
        "bootstrap": src.pin.hex(),
        "archiveLoader": "research.r20_small39.replay.load",
        "coldBuildNs": cold,
        "reloadNs": reload_ns,
        "restartBytes": file.stat().st_size,
        "proofSetSha256": digest.hexdigest(),
        "links": links,
        "warm": stats(warm),
        "rebuild": stats(rebuild),
        "memory": {
            "cold": memory(build),
            "warm": memory(lambda: ix.history(old, target, **pins)),
            "rebuild": memory(lambda: history(frames, old, target)),
        },
        "checks": tests(src, ix, work),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archives", type=Path)
    cli.add_argument("work", type=Path)
    args = cli.parse_args()
    check(
        shutil.disk_usage(args.work.parent).free > 16 * 2**30 + 50 * 2**20,
        "disk margin",
    )
    args.work.mkdir()
    result = {
        "python": sys.version.split()[0],
        "platform": platform.system(),
        "cases": {},
    }
    for name in ("action-c", "turn-d"):
        result["cases"][name] = measure(args.archives, name, args.work / name)
        print(name, "passed", flush=True)
    data = json.dumps(result, indent=2, sort_keys=True).encode() + b"\n"
    (args.work / "report.json").write_bytes(data)
    print(sha256(data).hexdigest())


if __name__ == "__main__":
    main()
