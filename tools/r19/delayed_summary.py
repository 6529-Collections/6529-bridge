"""Compare closed proofclock receipts on two fresh local Prague chains.

This extracts a reproducible measurement after delayed_cost checks the actual
chain. A receipt report cannot certify a checkpoint or replace the verifier.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from reader.codec import check

from . import delay_pair
from .compact import hx, read
from .delayed_cost import PIN, WALLET
from .sepolia import ROOT

SUMMARY = ROOT / "fixtures/r19/compact/delayed-summary.json"
EPOCHS = (86, 87, 90, 96, 98, 100, 101, 102, 103, 105)
HISTORY = "1108b289253b66b7b6bd0035269287c317ac1907cb613108676406d62550c705"
PIN_SHA256 = "06cbe4f2d6bff2d9d86e498b742296575128d447e05681ede8b19b37d90861c5"


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")
    return sha256(data).hexdigest()


def totals(rows):
    return {field: sum(r[field] for r in rows) for field in ("gas", "size", "duplicateGas")}


def summarize(prefix, report):
    check(
        prefix["pin"] == PIN_SHA256
        and prefix["historySha256"] == "0x" + HISTORY
        and prefix["recordList"] == delay_pair.RECORDS
        and prefix["actualSlot"] == 900
        and prefix["slotMs"] == 30_000
        and prefix["height"] == 860,
        "expected the closed 900-slot prefix",
    )
    check(report["bootstrap"] == hx(PIN), "wrong delayed bootstrap")
    installs = report["deployments"]
    check([x["action"] for x in installs] == ["state-reader", "verifier"], "wrong local deployments")
    prev = 0
    rows = []
    callers = set()
    stable = []
    for epoch, tx, repeat, claim in zip(
        EPOCHS, report["updates"], report["repeats"], report["observations"], strict=True
    ):
        check(tx["action"] == "advance" and repeat["action"] == "duplicate", "wrong action")
        check(
            tx["calldata"] == repeat["calldata"]
            and tx["size"] == repeat["size"]
            and tx["number"] + 1 == repeat["number"]
            and tx["sender"] != repeat["sender"],
            "wrong duplicate",
        )
        callers.update((tx["sender"], repeat["sender"]))
        check(
            tx["start"] == prev < tx["end"]
            and tx["epoch"] == claim["epoch"] == epoch
            and tx["parent"] + 1 == tx["target"] < tx["support"] <= prefix["height"]
            and tx["targetEpoch"] - epoch in (2, 3, 4)
            and tx["supportEpoch"] - tx["targetEpoch"] in (1, 2)
            and tx["supportSlot"] // 8 == tx["supportEpoch"]
            and tx["weight"] == 5
            and tx["active"] == 6,
            "different support",
        )
        check(
            claim["status"] == "verified"
            and claim["destinationHash"] == repeat["block"]
            and claim["destinationBlock"] == repeat["number"]
            and claim["height"] == tx["end"]
            and claim["root"] == tx["root"]
            and claim["stateCommitment"] == tx["state"]
            and claim["slot"] == epoch * 8
            and claim["wallet"] == hx(WALLET)
            and claim["day"] == 20746
            and claim["walletTDH"] == claim["identityTDH"] == 25663,
            "different TDH result",
        )
        # Simulation timestamps and transaction hashes depend on the fresh local chain.
        stable.append(
            [
                {
                    k: v
                    for k, v in part.items()
                    if k not in {"block", "tx", "destinationHash", "submitMs", "buildMs"}
                }
                for part in (tx, repeat, claim)
            ]
        )
        item = {
            k: tx[k]
            for k in (
                "epoch",
                "end",
                "root",
                "targetEpoch",
                "target",
                "supportEpoch",
                "support",
                "supportSlot",
                "weight",
                "gas",
                "size",
                "calldata",
            )
        }
        item.update(
            duplicateGas=repeat["gas"],
            claimGasEstimate=claim["gasEstimate"],
            claimBytes=claim["callBytes"],
            ageAtSupportSeconds=30 * (tx["supportSlot"] - claim["slot"]),
        )
        rows.append(item)
        prev = tx["end"]
    check(len(callers) == 2, "expected two local callers")
    return {
        "bootstrap": hx(PIN),
        "prefixSha256": PIN_SHA256,
        "historySha256": HISTORY,
        "recordsSha256": delay_pair.RECORDS,
        "slotMs": prefix["slotMs"],
        "destination": "Prague 31337",
        "readerGas": report["reader"]["gas"],
        "deploymentGas": [x["gas"] for x in installs],
        "totals": totals(rows),
        "measurementsSha256": digest(stable),
        "wallet": hx(WALLET),
        "day": 20746,
        "walletTDH": 25663,
        "identityTDH": 25663,
        "updates": rows,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("prefix", type=Path, help="verified.json from the closed 900-slot export")
    p.add_argument("reports", type=Path, nargs="+")
    p.add_argument("--output", type=Path, help="write a new file instead of comparing with the fixture")
    a = p.parse_args()
    pin = read(a.prefix)
    result = summarize(pin, read(a.reports[0]))
    for path in a.reports[1:]:
        check(result == summarize(pin, read(path)), "repeat measurements differ")
    if a.output:
        with a.output.open("x", encoding="ascii", newline="\n") as output:
            output.write(json.dumps(result, sort_keys=True, indent=2) + "\n")
    else:
        check(result == read(SUMMARY), "reference measurements differ")
    print(result["measurementsSha256"], result["totals"])


if __name__ == "__main__":
    main()
