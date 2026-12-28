"""Compare archived height 304 costs and project schedules from the measured jobs."""
import json
from pathlib import Path

from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE, check, digest, verified
from research.indexed.state_machine import Step
from . import proving_cost

RANGE = Path(__file__).with_name("range_cost.json")
RANGE_SHA = "5a7dcb96884f1d3cf6e23d52a0898b0d06c0a22a9e6ba92bcffc72a92d4d8432"


def range_jobs(data, archive):
    """Check the archived claims against the indexed wires before replacing one job."""
    spec = json.loads(verified(HERE / "choice.json", data["manifests"]["choice"]))
    case = spec["tests"]["two"]
    for record, wire in zip(archive["steps"], case["steps"], strict=True):
        step = Step.load(wire, case["latest"])
        check(record["height"] == step.height and record["claimSha256"] == digest(step.claim),
              "different native claim")
    terminal = archive["terminal"]
    statement = step.claim[:32]
    check(step.height == 304 and terminal["statement"] == "0x" + statement.hex(), "statement")
    public = b"".join(int(x, 16).to_bytes(16, "little") for x in terminal["publicInput"])
    check(public == keccak(bytes.fromhex(terminal["program"]) + statement), "public input")
    rows = data["jobs"]
    check(rows[-2]["receiptSha256"] == archive["archives"]["stage2"]
          and rows[-1]["children"] == [rows[-2]["label"]] and rows[-1]["type"] == "stage3",
          "different stage two")
    # stage3Ms is internal to the terminal process and already included in ms.
    check(0 < terminal["stage3Ms"] <= terminal["ms"], "terminal timing")
    return rows[:-1] + [dict(rows[-1], label="range-routine", ms=terminal["ms"],
                            peakBytes=terminal["peakBytes"], receiptSha256=archive["archives"]["job"])]


def project(rows, workers, memory_bytes):
    """Nonpreemptive list schedule. Reserve each job's measured peak for its entire run."""
    check(type(workers) is int and workers > 0 and type(memory_bytes) is int and memory_bytes > 0,
          "invalid capacity")
    done = {r["label"] for r in rows if r["reused"]}
    pending = {r["label"]: r for r in rows if not r["reused"]}
    check(len(done) + len(pending) == len(rows) and done.isdisjoint(pending), "duplicate job")
    busy = {}
    now = peak = parallel = 0
    while pending or busy:
        used = sum(size for _, size in busy.values())
        # Start ready folds first. Break ties by longer duration, then stable label.
        ready = [r for r in pending.values() if done.issuperset(r["children"])]
        ready.sort(key=lambda r: (not r["children"], -r["ms"], r["label"]))
        for row in ready:
            if len(busy) >= workers:
                break
            if used + row["peakBytes"] > memory_bytes:
                continue
            name = row["label"]
            del pending[name]
            busy[name] = now + row["ms"], row["peakBytes"]
            used += row["peakBytes"]
        check(busy, "insufficient memory or blocked dependencies")
        peak = max(peak, used)
        parallel = max(parallel, len(busy))
        now = min(end for end, _ in busy.values())
        for name in [k for k, (end, _) in busy.items() if end == now]:
            done.add(name)
            del busy[name]
    return dict(workers=workers, memoryBytes=memory_bytes, simultaneousJobs=parallel,
                peakReservedBytes=peak, projectedMs=now)


def report():
    measured = proving_cost.report()
    data = json.loads(verified(proving_cost.JOBS, proving_cost.JOBS_SHA))
    archive = json.loads(verified(RANGE, RANGE_SHA))
    rows = range_jobs(data, archive)
    first, update = archive["steps"]
    gas = dict(setup=sum(map(sum, archive["setup"].values())),
               first296=sum(tx["gas"] for tx in first["calls"]),
               update304=sum(tx["gas"] for tx in update["calls"]))
    scenarios = [(1, 64), (4, 64), (8, 64), (8, 128)]
    schedules = {key: [project(jobs, n, gib << 30) for n, gib in scenarios]
                 for key, jobs in (("indexed", data["jobs"]), ("range", rows))}
    return dict(height=304, statement=archive["terminal"]["statement"],
                evidence="Summed archived job durations. The alternate proof and gas are receipt evidence only.",
                indexed=dict(proofSha256=data["proofSha256"], terminalMs=data["jobs"][-1]["ms"],
                             after296=measured["after296"]),
                range=dict(proofSha256=update["proofSha256"], proofBytes=update["proofBytes"],
                           terminalMs=rows[-1]["ms"], cold=proving_cost.price(rows),
                           after296=proving_cost.price([r for r in rows if not r["reused"]]),
                           gas=gas, through304Gas=sum(gas.values())),
                pricing=dict(rate=measured["rate"], hourlyUsd=measured["hourlyUsd"], scope=measured["scope"]),
                assumptions="After 296 with all inputs ready. Four CPU slots per worker. Fixed durations, "
                            "shared memory budget, no contention, transfer, queue or chain delay.",
                projections=schedules)


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
