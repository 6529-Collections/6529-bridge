"""Compare two saved runs with the original public files without accessing RPC."""

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from .fixture import BATCH, METADATA_SHA256, PINS, SIGNATURE, WIDTH, check, validate
from .local import CAP, GAS, GATE_INIT, RUNTIME, SENDERS

EXPECTED_ERRORS = {
    "callerSlot": "BadRow",
    "callerSlotSameLeaf": "BadRow",
    "callerAndRowSameLeaf": "BadDuty",
    "physicalLeaf": "WrongLeaf",
    "role": "BadRow",
    "identity": "BadRow",
    "message": "BadDuty",
    "publicKey": "InvalidSignature",
    "signature": "InvalidSignature",
    "truncated": "BadGroup",
    "extended": "BadGroup",
    "empty": "BadGroup",
}


def load(p):
    return json.loads(p.read_bytes())


def static(v):
    if isinstance(v, dict):
        return {k: static(x) for k, x in v.items() if not k.endswith("Ms")}
    if isinstance(v, list):
        return [static(x) for x in v]
    return v


def enc(x):
    return x.to_bytes(32, "big")


def check_bill(tx, n, records):
    """Rebuild ABI and Prague charges independently of the measurement encoder."""
    args = b"".join(map(enc, (n, tx["slot"], tx["offset"], 128, len(records))))
    selector = keccak(b"verify(uint32,uint64,uint32,bytes)")[:4]
    call = selector + args + records + bytes(-len(records) % 32)
    check(
        len(call) == tx["bytes"] <= CAP
        and tx["calldataKeccak"] == "0x" + keccak(call).hex(),
        "ABI",
    )
    check(tx["rowsKeccak"] == "0x" + keccak(records).hex(), "group digest")
    nonzero = len(call) - call.count(0)
    tokens = len(call) + 3 * nonzero
    check(nonzero == tx["nonzero"], "nonzero byte count")
    check(
        tx["floor"] == 21000 + 10 * tokens == tx["gas"] <= GAS, "unexpected data charge"
    )
    check(
        tx["intrinsic"] == 21000 + 4 * tokens and 0 < tx["executionGas"] < tx["gas"],
        "gas",
    )


def check_totals(summary, txs):
    check(len(txs) == summary["calls"] == summary["floorBound"] > 0, "call count")
    for field in ("gas", "floor", "executionGas", "rows", "bytes"):
        name = {"rows": "duties", "bytes": "calldata"}.get(field, field)
        check(sum(tx[field] for tx in txs) == summary[name], f"{name} total")
    check(max(tx["bytes"] for tx in txs) == summary["maxBytes"], "maximum size")
    check(max(tx["gas"] for tx in txs) == summary["maxGas"], "maximum gas")


def check_groups(n, raw, txs, summary, prior_txs):
    pos = 0
    sigs = {slot: sha256() for slot in range(8, 16)}
    for i, tx in enumerate(txs):
        count, slot, offset = tx["rows"], tx["slot"], tx["offset"]
        check(0 < count <= BATCH and 8 <= slot < 16 and offset >= 0, "group bounds")
        a = (slot - 8) * n // 8 + 2 * (slot - 8)
        b = (slot - 7) * n // 8 + 2 * (slot - 7)
        check(
            a + offset == pos and count == min(BATCH, b - pos),
            "missing, duplicate or out-of-slot rows",
        )
        records = raw[pos * WIDTH : (pos + count) * WIDTH]
        for j in range(count):
            row = records[j * WIDTH : (j + 1) * WIDTH]
            check(int.from_bytes(row[1:9], "big") == slot, "wrong slot")
            sigs[slot].update(row[-SIGNATURE:])
        check_bill(tx, n, records)
        check(
            tx["block"] == len(prior_txs) + 1 and tx["tx"] not in prior_txs,
            "receipt order",
        )
        check(tx["sender"] == SENDERS[i % 2], "sender")
        prior_txs.add(tx["tx"])
        pos += count

    check(pos == summary["duties"] == n + 16, "duty count")
    check(summary["senders"] == Counter(tx["sender"] for tx in txs), "sender totals")
    check_totals(summary, txs)
    for slot, recorded in zip(sigs, summary["slots"], strict=True):
        check(
            slot == recorded["slot"]
            and sigs[slot].hexdigest() == recorded["sigs_sha256"],
            "slot digest",
        )
        check_totals(recorded, [tx for tx in txs if tx["slot"] == slot])
    check(
        summary["highestSlotGas"] == max(slot["gas"] for slot in summary["slots"]),
        "peak slot gas",
    )


def audit(data, first, second):
    check(first.resolve() != second.resolve(), "supply two distinct result directories")
    results = load(first / "report.json")
    check(
        static(results) == static(load(second / "report.json")), "run summaries differ"
    )
    check(
        results["hardfork"] == "prague" and results["chainId"] == 31337, "wrong network"
    )
    check(results["metadataSha256"] == METADATA_SHA256, "metadata pin")
    check(
        (results["batchCap"], results["maxGas"], results["maxBytes"])
        == (BATCH, GAS, CAP),
        "bounds",
    )
    setup = results["setupOnce"]
    check(setup["runtime"]["xmss"]["hash"] == "0x" + RUNTIME, "runtime pin")
    check(setup["initCodeHash"] == "0x" + GATE_INIT, "benchmark pin")
    check(
        setup["block"] == 1 and 0 < setup["gas"] <= GAS and 0 < setup["bytes"] <= CAP,
        "setup bounds",
    )
    prior_txs = {setup["tx"]}
    all_txs = []
    for n, summary in zip(PINS, results["fixtures"], strict=True):
        file = f"n{n}.json"
        item = load(first / file)
        check(
            static(item) == static(load(second / file)), "replayed inputs or gas differ"
        )
        txs = item.pop("receipts")
        check(
            summary == item and summary["keys"] == summary["votes"] == n,
            "fixture report disagrees",
        )
        check(summary["proposals"] == summary["randomness"] == 8, "extra duties")
        check(
            summary["rejectionsPerSender"] == EXPECTED_ERRORS, "wrong control results"
        )
        raw = (data / f"n{n}-b2.bin").read_bytes()
        check(summary["originalBytes"] == len(raw), "input size")
        validate(
            n,
            raw,
            {
                "sha256": summary["originalSha256"],
                "bytesPerEpoch": summary["signatureBytes"],
            },
        )
        check_groups(n, raw, txs, summary, prior_txs)
        check(
            summary["gasPerDuty"] == round(summary["gas"] / (n + 16), 2), "gas per duty"
        )
        check(
            summary["requiredGasPerSecondAt240s"] == round(summary["gas"] / 240, 2),
            "gas per second",
        )
        check(
            summary["gasWithStandaloneSetup"] == summary["gas"] + setup["gas"],
            "setup gas",
        )
        check(
            summary["bytesWithStandaloneSetup"] == summary["calldata"] + setup["bytes"],
            "setup bytes",
        )
        all_txs.extend(txs)

    totals = results["allCalls"]
    check_totals(totals, all_txs)
    check(
        results["gasIncludingOneSetup"] == totals["gas"] + setup["gas"], "aggregate gas"
    )
    check(
        results["calldataIncludingOneSetup"] == totals["calldata"] + setup["bytes"],
        "aggregate bytes",
    )
    return {
        "comparedRuns": 2,
        "callsPerRun": totals["calls"],
        "dutiesPerRun": totals["duties"],
        "allCallsAtDataFloor": True,
        "gasWithOneSetup": results["gasIncludingOneSetup"],
        "bytesWithOneSetup": results["calldataIncludingOneSetup"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for opt in ("data", "first", "second"):
        parser.add_argument("--" + opt, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.data, args.first, args.second), indent=2))
