"""Offline direct-verification cost of the five retained public scale fixtures.

Choose a new output directory, with the pinned files and the compiled
RawSignatures artifact explicitly named. There is no external RPC option.
"""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from .controls import check_controls
from .fixture import (
    BATCH,
    METADATA_SHA256,
    PINS,
    SIGNATURE,
    WIDTH,
    check,
    groups,
    start,
    validate,
)
from .local import CAP, GAS, SENDERS, deploy, elapsed, execute, node

ROOT = Path(__file__).resolve().parents[2]


def group_totals(items):
    return {
        "calls": len(items),
        "duties": sum(x["rows"] for x in items),
        "calldata": sum(x["bytes"] for x in items),
        "gas": sum(x["gas"] for x in items),
        "floor": sum(x["floor"] for x in items),
        "executionGas": sum(x["executionGas"] for x in items),
        "maxGas": max(x["gas"] for x in items),
        "maxBytes": max(x["bytes"] for x in items),
        "floorBound": sum(x["gas"] == x["floor"] for x in items),
        "timingMs": {
            k: round(sum(x[k] for x in items), 3)
            for k in ("encodeMs", "ethCallMs", "receiptMs", "inputAuditMs")
        },
    }


def measure_one(local, folder, size, info, setup, dest):
    started = perf_counter_ns()
    data = (folder / f"n{size}-b2.bin").read_bytes()
    validate(size, data, info)
    checked = elapsed(started)
    gate = setup["address"]
    first_block = int(local.rpc("eth_blockNumber"), 16)
    controls = check_controls(local, gate, size, data[:WIDTH])
    reports = []
    after_checks = perf_counter_ns()
    observed = sha256()
    for i, (slot, offset, batch) in enumerate(groups(size, data)):
        observed.update(batch)
        bill = execute(local, gate, size, slot, offset, batch, i % 2)
        check(bill["block"] == first_block + i + 1, "interleaved local transaction")
        reports.append(bill)
    group_ms = elapsed(after_checks)
    check(observed.hexdigest() == PINS[size], "different reassembled epoch")
    check(len({x["tx"] for x in reports}) == len(reports), "duplicated call")
    check({x["sender"] for x in reports} == set(SENDERS), "second sender missing")
    slots = []
    for j in range(8):
        slot = 8 + j
        totals = group_totals([x for x in reports if x["slot"] == slot])
        check(totals["duties"] == start(size, j + 1) - start(size, j), "missing duty")
        signatures = sha256()
        for row in range(start(size, j), start(size, j + 1)):
            signatures.update(data[row * WIDTH + 125 : (row + 1) * WIDTH])
        slots.append(dict(totals, slot=slot, sigs_sha256=signatures.hexdigest()))
    frame = group_totals(reports)
    check(
        frame["duties"] == size + 16
        and frame["maxGas"] <= GAS
        and frame["maxBytes"] <= CAP,
        "batch bounds",
    )
    combined = dict(
        frame,
        keys=size,
        votes=size,
        proposals=8,
        randomness=8,
        signatureBytes=SIGNATURE * (size + 16),
        originalBytes=len(data),
        originalSha256=PINS[size],
        gasWithStandaloneSetup=setup["gas"] + frame["gas"],
        bytesWithStandaloneSetup=setup["bytes"] + frame["calldata"],
        gasPerDuty=round(frame["gas"] / frame["duties"], 2),
        requiredGasPerSecondAt240s=round(frame["gas"] / 240, 2),
        highestSlotGas=max(q["gas"] for q in slots),
        inputChecksMs=round(checked, 3),
        groupWallMs=round(group_ms, 3),
        totalWallMs=round(elapsed(started), 3),
        rejectionsPerSender=controls,
        slots=slots,
        senders=dict(Counter(z["sender"] for z in reports)),
    )
    (dest / f"n{size}.json").write_text(
        json.dumps(dict(combined, receipts=reports), indent=2)
    )
    print(
        size,
        frame["duties"],
        frame["calls"],
        frame["calldata"],
        frame["gas"],
        frame["executionGas"],
        frame["floorBound"],
        round(group_ms, 1),
        flush=True,
    )
    return combined, reports


def run(folder, metadata, artifact, dest):
    metadata_raw = metadata.read_bytes()
    check(sha256(metadata_raw).hexdigest() == METADATA_SHA256, "metadata pin")
    info = json.loads(metadata_raw)
    check(
        info["wire"]["fixtureBits"] == 2
        and info["wire"]["slotSeconds"] == 30
        and info["wire"]["epochSeconds"] == 240,
        "wrong fixture settings",
    )
    init = ROOT / "fixtures/r19/lean-xmss/init.bin"
    dest.mkdir(parents=True, exist_ok=False)
    receipts = []
    rows = []
    started = perf_counter_ns()
    with node(dest) as local:
        _, setup = deploy(local, artifact, init)
        for n in PINS:
            row, details = measure_one(
                local, folder, n, info["observations"][str(n)], setup, dest
            )
            rows.append(row)
            receipts.extend(details)
        check(
            int(local.rpc("eth_blockNumber"), 16) == 1 + len(receipts),
            "unexpected local action",
        )
        for account in SENDERS:
            check(
                int(local.rpc("eth_getBalance", [account, "latest"]), 16) == 0,
                "unexpected balance",
            )
        client = local.client
    aggregate = group_totals(receipts)
    result = {
        "purpose": "Independent raw signature cost only. No key enrollment, bridge claim or quorum.",
        "hardfork": "prague",
        "chainId": 31337,
        "client": client,
        "maxGas": GAS,
        "maxBytes": CAP,
        "batchCap": BATCH,
        "metadataSha256": METADATA_SHA256,
        "artifactSha256": sha256(artifact.read_bytes()).hexdigest(),
        "setupOnce": setup,
        "fixtures": rows,
        "allCalls": aggregate,
        "gasIncludingOneSetup": aggregate["gas"] + setup["gas"],
        "calldataIncludingOneSetup": aggregate["calldata"] + setup["bytes"],
        "totalWallMs": round(elapsed(started), 3),
    }
    (dest / "report.json").write_text(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("data", "metadata", "artifact", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args()
    run(args.data, args.metadata, args.artifact, args.output)
