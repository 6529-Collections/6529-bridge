"""Reconcile the archived height 304 jobs with the indexed proofs, offline."""
from decimal import Decimal
import json
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE, check, digest, verified
from .trial import fixtures


JOBS = Path(__file__).with_name("proving_jobs.json")
JOBS_SHA = "d7e384ec0d42fc1e9151c394b753b2914b5d804d54971daf5aada44a536750d5"
HOURLY = Decimal("5.542")
PATH_OFFSET = 36_928  # Fixed opening position in this particular height 304 proof.


def restore(prepare, confirm, page):
    """Put the fixed program siblings omitted from the two calls back in wire order."""
    frame, paths = decode(["bytes", "(bytes32,bytes32,bytes32,bytes32)", "bytes",
                           "bytes", "bytes32", "bytes", "bytes"], prepare[4:])[-2:]
    _, short = decode(["bytes", "bytes"], confirm[4:])
    check(len(page) in (16384, 131072, 262144, 524288, 2097152) and len(frame) == 128 + 68 * 17, "profile")
    # Heap index 1 is the root. The fixture contains the entire bottom level.
    level = [page[i:i+32] for i in range(0, len(page), 32)]
    nodes = [b""] * len(level) + level
    for i in range(len(level) - 1, 0, -1):
        nodes[i] = keccak(nodes[2*i] + nodes[2*i+1])
    check(nodes[1] == frame[:32], "fixed root")
    ids = {2**32 + int.from_bytes(frame[i:i+4], "big") for i in range(96, 164, 4)}
    check(len(ids) == 17, "query count")
    missing = []
    while ids != {1}:
        for k in sorted(ids, reverse=True):
            if k < len(nodes) and k ^ 1 not in ids:
                missing.append(nodes[k ^ 1])
        ids = {k // 2 for k in ids}
    count = int.from_bytes(paths[:2], "big")
    end = 2 + count * 32
    check(end <= len(paths) and PATH_OFFSET < len(short), "opening bounds")
    full = (count + len(missing)).to_bytes(2, "big") + paths[2:end] + b"".join(missing) + paths[end:]
    return short[:PATH_OFFSET] + full + short[PATH_OFFSET:]


def price(rows):
    """One dedicated instance for a single serial run, rounded once for all jobs."""
    elapsed = sum(job["ms"] for job in rows)
    seconds = max(60, (elapsed + 999) // 1000)
    return dict(jobs=len(rows), measuredMs=elapsed, peakBytes=max(job["peakBytes"] for job in rows),
                billedSeconds=seconds, dedicatedUsd=f"{HOURLY * seconds / 3600:.6f}")


def costs(data):
    rows = data["jobs"]
    seen, receipts, reused = set(), set(), set()
    for job in rows:
        name, receipt = job["label"], job["receiptSha256"]
        check(name not in seen and receipt not in receipts, "duplicate job")
        check(set(job["children"]) <= seen, "missing prerequisite")
        check(type(job["reused"]) is bool and type(job["ms"]) is int and job["ms"] > 0
              and type(job["peakBytes"]) is int and job["peakBytes"] > 0, "invalid measurement")
        if job["reused"]:
            check(set(job["children"]) <= reused, "inconsistent reuse")
            reused.add(name)
        seen.add(name)
        receipts.add(receipt)
    children = {child for job in rows for child in job["children"]}
    check(seen - children == {"stripe-routine"} and "stripe-routine" not in reused, "terminal job")
    cold = price(rows)
    after = price([job for job in rows if not job["reused"]])
    check(data["totals"] == dict(coldMs=cold["measuredMs"], incrementalMs=after["measuredMs"],
                                 reusedMs=cold["measuredMs"] - after["measuredMs"],
                                 peakBytes=cold["peakBytes"]), "job totals")
    return dict(cold=cold, after296=after)


def report():
    data = json.loads(verified(JOBS, JOBS_SHA))
    for profile in ("choice", "cached"):
        spec = json.loads(verified(HERE / (profile + ".json"), data["manifests"][profile]))
        page = verified(HERE / "fixtures" / (profile + ".bin"), spec["pageHash"])
        for case in spec["tests"].values():
            step = case["steps"][-1]
            check(step["height"] == data["height"] == 304, "height")
            proof = restore(*fixtures(step), page)
            check(len(proof) == data["proofBytes"] and digest(proof) == data["proofSha256"], "proof")
    return dict(height=304, proofSha256=data["proofSha256"], proofBytes=data["proofBytes"],
                rate="us-east-1 Windows r8i.12xlarge On-Demand", hourlyUsd=str(HOURLY),
                scope="Dedicated equivalent from summed job wall times. Excludes queueing, gas and other charges.",
                **costs(data))


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
