"""Verify an eight-CPU run of the full height-304 proof dependency graph."""
import argparse
import json
from pathlib import Path

from research.indexed.compile_lab import check, digest, verified
from .bond_run import start
from .clock20 import MEASURED, PINS20
from .proving_cost import JOBS, JOBS_SHA

HERE = Path(__file__).parent
EVIDENCE = HERE / "timing20.json"
PHASES = ("inputUs", "cutUs", "endTreeUs", "endUs")
CLOCKS = ("startUs", "endUs", "checkedUs")


def compact(root, *, returning=False):
    """Export relative times only, keeping the inputs and private job records local."""
    raw = (root / "observed.json").read_bytes()
    data = json.loads(raw)
    jobs = json.loads(verified(JOBS, JOBS_SHA))["jobs"]
    index = {job["label"]: i for i, job in enumerate(jobs)}
    records = []
    for row in data["rows"]:
        name = row["label"]
        check(name in index and json.loads((root / name / "measured.json").read_bytes()) == row, "job record")
        for filename, pin in row["proofFiles"].items():
            check(filename and filename not in (".", "..") and Path(filename).name == filename, "output file")
            verified(root / name / filename, pin)
        records.append([index[name], row["lane"], row["threads"], *(row[k] for k in CLOCKS)])
    result = {k: data[k] for k in PHASES}
    result.update(sourceSha256=digest(raw), jobsSha256=JOBS_SHA, peakBytes=data["peak"],
                  proofSha256=data["rows"][-1]["proofFiles"]["proof.bin"], rows=records)
    if returning:
        result["hits"] = [index[n] for n in data["hits"]]
    validate(result, returning=returning)
    return result


def validate(data, *, returning=False):
    jobs = json.loads(verified(JOBS, JOBS_SHA))["jobs"]
    hits = [i for i, job in enumerate(jobs) if job["reused"]] if returning else []
    check(data.get("hits", []) == hits and all(type(i) is int for i in data.get("hits", [])), "cache")
    check(data["jobsSha256"] == JOBS_SHA and len(data["rows"]) + len(hits) == len(jobs) == 408, "job count")
    check(all(type(data[k]) is int and data[k] > 0 for k in PHASES), "invalid phase times")
    start, cut, tree, end = [data[k] for k in PHASES]
    check(start < cut < tree < end and 0 < data["peakBytes"] <= 88 << 30, "run limits")
    busy = [0, 0]
    seen = {}
    for i in hits:
        job = jobs[i]
        check(i < 401 and set(job["children"]) <= seen.keys(), "incomplete cache")
        seen[job["label"]] = cut
    tail = {}
    for row in data["rows"]:
        check(len(row) == 6 and all(type(x) is int for x in row), "invalid job timing")
        i, lane, threads, a, b, c = row
        check(0 <= i < len(jobs) and lane in (0, 1), "invalid job")
        job = jobs[i]
        name = job["label"]
        check(name not in seen and a < b <= c, "duplicate or invalid interval")
        check(all(child in seen and seen[child] <= a for child in job["children"]), "dependency order")
        if i < 401:
            lo, hi = (start, cut) if job["reused"] else (cut, tree)
            check(threads == 4 and lo <= a < c <= hi, "tree phase")
        else:
            check(threads == 8 and lane == 0 and tree <= a < c <= end, "final phase")
            tail[name] = b - a
        check(a >= busy[lane], "concurrent worker reuse")
        busy[lane] = seen[name] = c
    check(seen["stripe-routine"] == max(seen.values()) and len(tail) == 7, "terminal proof")
    elapsed = {"returningUs" if returning else "coldUs": end}
    return dict(jobs=len(seen), peakBytes=data["peakBytes"], **elapsed, inputUs=start,
                prefixJobs=sum(job["reused"] for job in jobs), prefixUs=cut-start,
                newTreeUs=tree-cut, finalUs=end-tree, suffixUs=end-cut, stagesUs=tail,
                proofSha256=data["proofSha256"])


def budget(ready_us):
    """Apply the real bidding policy to a measured duration, rounding time up."""
    worker = "0x" + "11" * 20
    check(type(ready_us) is int and ready_us > 0, "duration")
    seconds = (ready_us + 999_999) // 1_000_000
    output = {}
    for kind in ("scheduled", "accelerated", "early"):
        early = kind == "early"
        sale = start("accelerated" if early else kind, worker, windowed=not early, early=early)
        allowed = min(sale.bind_at, sale.deadline - 300) - sale.choice
        fits = sale.fits(seconds, 300)
        check(fits == (seconds < allowed), "bidding policy drift")
        output[kind] = dict(exclusiveSeconds=allowed, proofSeconds=seconds, eligible=fits)
    return output


SHA = "d7582bfed101bc25e98ff3847a745b55939dcd4dd9812b587e7eff7d6db3cd0e"


def summary(data):
    report = validate(data)
    check(report["proofSha256"] == MEASURED and digest((HERE / "height304.bin").read_bytes()) == MEASURED,
          "measured proof")
    return measured_summary(data, report, report["coldUs"])


def measured_summary(data, report, elapsed_us):
    update = data["update"]
    ready = update["readyElapsedUs"]
    # The observer notices the sealed output, returns to the dispatcher,
    # then starts its packing timer. Keep the transition in elapsed time.
    handoff = ready - elapsed_us - update["completionLagUs"] - update["packingUs"]
    check(handoff >= 0 and update["completionLagUs"] >= 0 and update["packingUs"] > 0, "packing clock")
    for a, b, delta in (("ready", "delivered", "deliveryUs"), ("delivered", "checked", "payoutCheckUs")):
        elapsed = update[b + "ElapsedUs"] - update[a + "ElapsedUs"]
        check(elapsed > 0 and abs(elapsed - update[delta]) <= 1, "receipt clock")
    rows = data["receipts"]
    check(rows.keys() == PINS20.keys(), "missing profile")
    for kind, row in rows.items():
        check((row["installedGas"], row["initialGas"]) == PINS20[kind][:2], "different installation")
        check(row["prepareGas"] + row["confirmGas"] == row["paidGas"] and
              row["prepareGas"] >= row["floors"][0] and row["confirmGas"] >= row["floors"][1], "gas")
    return dict(**report, update=update, handoffUs=handoff, auctions=budget(ready), receipts=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, help="Check a private run against the recorded job timings")
    args = parser.parse_args()
    evidence = json.loads(verified(EVIDENCE, SHA))
    if args.run:
        measured = compact(args.run)
        check(all(evidence[k] == v for k, v in measured.items()), "different run")
    print(json.dumps(summary(evidence), indent=2))
