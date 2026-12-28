"""Reduce local receipts to comparisons and compact audit hashes."""

import json

from reader.codec import check
from tools.r19.compact import read

from .archive import HORIZONS, PINS, PRE
from .build import MODES, PIN
from .meter import fingerprint


def receipts(rows):
    ordered = sorted(rows, key=lambda r: r["number"])
    entries = [r["receiptSha256"] for r in ordered]
    check(
        [r["number"] for r in ordered] == list(range(1, len(rows) + 1)),
        "missing receipt",
    )
    return {
        "count": len(entries),
        "orderedSha256": fingerprint(entries),
        "first": entries[0],
        "last": entries[-1],
    }


def compare(x, y):
    check(
        all(
            x[k] == y[k]
            for k in (
                "end",
                "root",
                "state",
                "daysPrepared",
                "bytes",
                "scope",
                "duplicateGas",
            )
        ),
        "different outcomes",
    )
    for a, b in zip(x["receipts"][2:], y["receipts"][2:], strict=True):
        check(
            all(
                a[k] == b[k]
                for k in (
                    "calldata",
                    "weight",
                    "root",
                    "accepted",
                    "size",
                    "rule",
                    "epoch",
                )
            ),
            "evidence divergence",
        )


def entry(report):
    rows = report["receipts"][2:]
    probe = report["limitProbe"]
    all_rows = report["receipts"] + report["losses"] + ([probe] if probe else [])
    start = [i for i, r in enumerate(rows) if r["restartMs"] is not None]
    check(len(start) == 1 and 0 < start[0] < len(rows), "expected one restart")
    check(
        report["gas"] == sum(r["gas"] for r in rows)
        and report["bytes"] == sum(r["size"] for r in rows),
        "different totals",
    )
    check(
        rows[-1]["action"] == "advance"
        and all(r["action"] == "prepare" and r["accepted"] == 0 for r in rows[:-1]),
        "wrong publication count",
    )
    return {
        k: report[k]
        for k in (
            "gas",
            "bytes",
            "finalGas",
            "maxGas",
            "maxBytes",
            "duplicateGas",
            "terminalLimit",
        )
    } | {
        "count": len(rows),
        "restartAfter": start[0],
        "terminalTx": rows[-1]["tx"],
        "terminalReceiptSha256": rows[-1]["receiptSha256"],
        "refusedProbe": None
        if not probe
        else {k: probe[k] for k in ("tx", "gas", "receiptSha256")},
        "receipts": receipts(all_rows),
    }


def summarize(work, label):
    height, signed, leaves, rosters, records = PINS[label]
    result = {
        "bootstrap": PIN,
        "anchorSha256": PRE,
        "signedThrough": height,
        "historySha256": signed,
        "leavesSha256": leaves,
        "rostersSha256": rosters,
        "recordsSha256": records,
        "deployments": {},
        "cases": [],
    }
    for mode in MODES:
        d = read(work / mode / "deployment.json")
        result["deployments"][mode] = {
            "contracts": d["contracts"],
            "bootstrapRefusals": d["rejected"],
            "gas": sum(i["gas"] for i in d["receipts"]),
            "size": sum(i["size"] for i in d["receipts"]),
            "receipts": receipts(d["receipts"]),
        }
    for n in HORIZONS[label]:
        pair = [read(work / mode / f"run-{n}.json") for mode in MODES]
        compare(*pair)
        x = pair[0]
        updates = x["receipts"][2:]
        e = updates[-1]["epoch"]
        detail = {
            "days": n,
            "height": x["end"],
            "root": x["root"],
            "state": x["state"],
            "epoch": e,
            "slot": 8 * e,
            "throughSlot": 8 * (e + 3),
            "rule": updates[-1]["rule"],
            "controls": x["controls"],
            "scope": x["scope"],
            "updateHashesSha256": fingerprint([r["calldata"] for r in updates]),
            "counts": sorted({tuple(r["weight"]) for r in updates}),
            "prepared": len(x["daysPrepared"]),
            "publications": x["publications"],
        }
        detail.update({mode: entry(y) for mode, y in zip(MODES, pair, strict=True)})
        result["cases"].append(detail)
    if label == "month":
        result["shorter"] = {}
        for mode in MODES:
            r = read(work / mode / "abandon.json")
            check(
                r["shortRoot"] == result["cases"][1]["root"]
                and r["root"] == result["cases"][2]["root"],
                "wrong rollback targets",
            )
            result["shorter"][mode] = {
                k: r[k]
                for k in (
                    "gas",
                    "size",
                    "daysPrepared",
                    "controls",
                    "shortRoot",
                    "root",
                    "completed",
                )
            } | {"receipts": receipts(r["deploy"] + r["updates"])}
    path = work / f"{label}.json"
    path.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path
