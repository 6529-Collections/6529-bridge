"""Sequential benchmark. Only the identical stale SDK response counts as a valid sample."""

import json
import subprocess
import sys
from contextlib import contextmanager
from hashlib import sha256
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from reader.codec import check, parse
from research import status_snapshot as snapshot

from .replay import WITNESS, _authenticate, pins

STALE_SHA256 = "d3e9b6401ea8330b22c965460e0c28d673e98c16da1ae8482412687305de0e30"
OBSERVED_MS = 23_398
SCENARIO_MS = 1_800_000 - 720_000 - 12_000 - 1_049_743


def _run(args):
    result = subprocess.run(
        args, stdin=subprocess.DEVNULL, capture_output=True, timeout=90, check=False
    )
    check(result.returncode == 0, "offline subprocess failed")
    return result.stdout


def _stale(raw):
    check(
        sha256(raw).hexdigest() == STALE_SHA256 and parse(raw)["ready"] is False,
        "different historical SDK reply",
    )


def _cold(checkpoint, sdk):
    """Fresh interpreters and temporary files. No attempt to flush operating system caches."""
    with TemporaryDirectory() as directory:
        start = perf_counter_ns()
        result = _run(
            [
                sys.executable,
                "-B",
                "-m",
                "research.status_snapshot",
                "--checkpoint",
                checkpoint,
                "--out",
                str(Path(directory) / "inputs"),
            ]
        )
        args = parse(result)["sdkArgs"]
        handoff = perf_counter_ns()
        _stale(_run(["node", str(sdk / "dist/cli.js"), *args]))
        done = perf_counter_ns()
    return {
        "pythonReplay": handoff - start,
        "nodeCli": done - handoff,
        "combined": done - start,
    }


@contextmanager
def _resident(sdk):
    args = [
        "node",
        str(Path(__file__).with_name("worker.mjs")),
        str(sdk / "dist/commands.js"),
        snapshot.NETWORK,
        snapshot.ROOT,
        "0x" + snapshot.SNAPSHOT_SHA256,
        STALE_SHA256,
    ]
    with subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as child:
        try:
            check(
                child.stdout.readline(128) == b"loaded\n", "SDK worker failed to load"
            )
            yield child
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
    check(child.returncode == 0, "SDK worker failed")


def _sample(checkpoint, worker, prefetch):
    inputs, stages, matched, start = _authenticate(checkpoint, prefetch)
    sent = perf_counter_ns()
    worker.stdin.write(json.dumps(inputs).encode("ascii") + b"\n")
    worker.stdin.flush()
    response = worker.stdout.readline(128)
    check(response.rstrip(b"\n").isdigit(), "unexpected SDK result")
    done = perf_counter_ns()
    stages.update(
        {
            "sdkCommand": int(response),
            "sdkRoundTrip": done - sent,
            "postMatchWithSdk": done - matched,
            "allLocal": done - start,
        }
    )
    return stages


def summary(rows):
    out = {}
    for key in rows[0]:
        samples = sorted(row[key] for row in rows)
        values = (
            samples[0],
            median(samples),
            samples[ceil(len(rows) * 0.95) - 1],
            samples[-1],
        )
        out[key] = dict(
            zip(
                ("min", "median", "p95", "max"),
                (round(value / 1_000_000, 6) for value in values),
                strict=True,
            )
        )
    return out


def measure(checkpoint, sdk, samples, cold):
    check(
        2 <= samples <= 100 and 1 <= cold <= 10,
        "use 2..100 pairs and 1..10 cold starts",
    )
    pins(checkpoint)
    sdk = sdk.resolve(strict=True)
    check(
        all(
            (sdk / "dist" / name).is_file()
            for name in ("commands.js", "cli.js", "freshness.js")
        ),
        "build the SDK first",
    )
    rows = {
        "cold": [_cold(checkpoint, sdk) for _ in range(cold)],
        "local": [],
        "prefetched": [],
    }
    with _resident(sdk) as worker:
        for i in range(-1, samples):
            for prefetch in (False, True) if i % 2 == 0 else (True, False):
                result = _sample(checkpoint, worker, prefetch)
                if i >= 0:  # One warmup pair is excluded.
                    rows["prefetched" if prefetch else "local"].append(result)
    summaries = {k: summary(v) for k, v in rows.items()}
    comparison = {}
    for mode in ("local", "prefetched"):
        timing = summaries[mode]["postMatchWithSdk"]
        comparison[mode] = {
            "medianAsPercentOfObservedInterval": round(
                100 * timing["median"] / OBSERVED_MS, 4
            ),
            "hypotheticalRemainingMsAtP95": round(SCENARIO_MS - timing["p95"], 6),
        }
    differences = [
        {
            "postMatchWithSdk": local["postMatchWithSdk"] - early["postMatchWithSdk"],
            "allLocal": local["allLocal"] - early["allLocal"],
        }
        for local, early in zip(rows["local"], rows["prefetched"], strict=True)
    ]
    return {
        "scenario": "offline-historical-status",
        "checkpoint": checkpoint,
        "executionBlock": snapshot.HEAD,
        "witnessSha256": WITNESS,
        "snapshotSha256": snapshot.SNAPSHOT_SHA256,
        "staleReplySha256": STALE_SHA256,
        "observedPostMatchMs": OBSERVED_MS,
        "hypotheticalHeadroomMs": SCENARIO_MS,
        "comparison": comparison,
        "summaryMs": summaries,
        "pairedLocalMinusPrefetchedMs": summary(differences),
        "rawNs": rows,
    }
