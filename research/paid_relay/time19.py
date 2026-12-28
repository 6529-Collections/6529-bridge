"""Measured schedule comparison for one eight-batch subtree of the height 304 update.

The two passes reverse batch dispatch and layout order. Each fold uses the
original child order. Optional --records checks the local proof receipts.
The projection uses recorded durations from several runs. It omits input
reconstruction and post-run file comparisons. It does not rerun the
remaining nodes or show a new end-to-end proof.

The offline driver used eight fresh processes with prover arguments
OUT prove leaf RAW PUBLIC, followed by one OUT prove node CHILD...
with the child directories in ascending order. Disjoint workers use
RAYON_NUM_THREADS equal to their allocated logical CPUs.
"""
import argparse
import json
from pathlib import Path

from research.indexed.compile_lab import check, verified
from . import latency, proving_cost

# The binary, inputs and verification parameters were the same in every layout.
PARENT = "sub-321-0"
CHILDREN = [f"batch-321-{i}" for i in range(8)]
RUNS_SHA = "423bfbd9f60facac577a4e5a08798cf6857f4eb27fd9ea26fd49bb05a8fbfb2a"
# Cumulative job memory high water after each forward layout, then both passes.
FORWARD_PEAKS = (11_277_336_576, 11_279_122_432, 22_452_035_584, 43_923_865_600)
PEAK_BYTES = 44_450_795_520
# Pass, workers, threads each, leaf wall us, fold wall us, driver gaps us.
# The fold ran on all allocated threads. The controller polled every 12 ms.
RUNS = (
    ("A", 1, 4, 106_746_460, 8_151_141, 10_841),
    ("A", 1, 8, 60_663_730, 5_362_342, 8_138),
    ("A", 2, 4, 48_828_106, 5_309_634, 10_254),
    ("A", 4, 2, 49_247_883, 6_074_209, 23_027),
    ("B", 4, 2, 45_850_414, 5_750_396, 19_707),
    ("B", 2, 4, 47_933_748, 5_974_476, 11_519),
    ("B", 1, 8, 65_354_183, 5_782_810, 10_702),
    ("B", 1, 4, 92_463_840, 8_044_774, 8_038),
)
PAIRED_MS = 278_406 + 145_235  # See range_replay.paired_run.


def duration(run, labels, workers, threads, directory):
    """Check the work per lane and return wall time and gaps on the last lane."""
    check((run["workers"], run["threads"]) == (workers, threads), "layout")
    rows = sorted(run["rows"], key=lambda row: row["beginUs"])
    check([row["label"] for row in rows] == labels, "dispatch order")
    end = [0] * workers
    busy = [0] * workers
    for row in rows:
        lane, start, stop = row["lane"], row["beginUs"], row["endUs"]
        check(0 <= lane < workers and end[lane] <= start < stop, "overlapping jobs")
        end[lane] = stop
        busy[lane] += stop - start
        check(row["archivedPublic"] and row["archivedProof"], "archive mismatch")
        folder = directory / run["tag"] / row["label"]
        for key in ("cpu.bin", "public.bin", "program.iv", "root.bin", "inner.bin", "carried.bin"):
            verified(folder / key, row["digests"][key])
        check("logMemory=21 logInvRate=4 controls=2" in (folder / "run.log").read_text(),
              "missing verification controls")
    wall = max(end)
    check(run["wallUs"] == wall, "wall time")
    return wall, wall - busy[end.index(wall)]


def read_records(directory):
    runs = json.loads(verified(directory / "all.json", RUNS_SHA))
    for run, peak in zip([*runs[:4], runs[-1]], (*FORWARD_PEAKS, PEAK_BYTES), strict=True):
        resources = directory / run["fold"]["tag"] / "resources.json"
        check(json.loads(resources.read_bytes())["peakBytes"] == peak, "cumulative peak")
    for row, (order, workers, threads, leaves, fold, gaps) in zip(runs, RUNS, strict=True):
        labels = CHILDREN if order == "A" else CHILDREN[::-1]
        wall, gap = duration(row, labels, workers, threads, directory)
        parent, rest = duration(row["fold"], [PARENT], 1, workers * threads, directory)
        check((wall, parent, gap + rest) == (leaves, fold, gaps), "timing record")


def report():
    data = json.loads(verified(proving_cost.JOBS, proving_cost.JOBS_SHA))
    archive = json.loads(verified(latency.RANGE, latency.RANGE_SHA))
    rows = [r for r in latency.range_jobs(data, archive) if not r["reused"]]
    jobs = {r["label"]: r for r in rows}
    check(jobs[PARENT]["children"] == CHILDREN, "unexpected subtree")
    full = [r for r in rows if r["type"] == "sub" and len(r["children"]) == 8]
    names = [label for r in full for label in [r["label"], *r["children"]]]
    check(len(full) == 32 and len(set(names)) == len(names) == 288, "full subtrees")
    rest_ms = sum(r["ms"] for r in rows[:-2] if r["label"] not in names)
    check(rest_ms == 379_289, "other work")
    layouts = {}
    for workers, threads in ((1, 4), (1, 8), (2, 4), (4, 2)):
        samples = [r for r in RUNS if r[1:3] == (workers, threads)]
        check([r[0] for r in samples] == ["A", "B"], "missing pass")
        times = [r[3] + r[4] for r in samples]
        # Each pass includes process startup, proof, verification, output and polling.
        # The archival tail and final two stages are disjoint from all 32 full groups.
        estimate_us = 1_000 * (rest_ms + PAIRED_MS) + len(full) * sum(times) // 2
        estimate = (estimate_us + 999) // 1_000
        seconds = (estimate + 999) // 1_000
        layouts[f"{workers}x{threads}"] = dict(
            leavesUs=[r[3] for r in samples], foldUs=[r[4] for r in samples],
            subtreeUs=times, gapsUs=[r[5] for r in samples], meanUs=sum(times) / 2,
            projectedMs=estimate, projectedDedicatedUsd=f"{proving_cost.HOURLY * seconds / 3600:.6f}")
    return dict(
        measured="Frame 321, batches 0-7 plus their parent. One proposal, one reveal and 127 votes.",
        gaps="Time outside child process intervals on the last finishing lane, plus fold launch gap.",
        cumulativePeakBytesAfterForwardLayouts=FORWARD_PEAKS, peakBytesAcrossTrials=PEAK_BYTES,
        results=layouts,
        archivedSubtreeMs=sum(jobs[name]["ms"] for name in [*CHILDREN, PARENT]),
        archivedFullGroupsMs=sum(jobs[name]["ms"] for name in names),
        projection="Repeat the mean subtree wall time 32 times. Other groups can have one "
                   "fewer duty. Use archived times for all other work, including two eight-CPU "
                   "range stages. No queue, transfers, chain delays or setup outside the "
                   "measured jobs. Dedicated compute only.",
        archivedOtherMs=rest_ms, pairedMs=PAIRED_MS, hourlyUsd=str(proving_cost.HOURLY))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path)
    args = parser.parse_args()
    if args.records is not None:
        read_records(args.records)
    print(json.dumps(report(), indent=2))
