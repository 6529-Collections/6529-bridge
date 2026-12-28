"""Reduce full reports, preserving input and mined receipt commitments."""

from pathlib import Path

from reader.codec import check
from research.long_link.evidence import receipts
from research.long_link.meter import fingerprint
from tools.r19.compact import read


def group(rows):
    return {
        "gas": sum(i["gas"] for i in rows),
        "bytes": sum(i["size"] for i in rows),
        "calls": len(rows),
    }


def summarize(log):
    days = log["target"]
    directory = Path(__file__).parent.parent / "long_link"
    ref = read(directory / ("month.json" if days == 30 else "year.json"))
    baseline = next(c for c in ref["cases"] if c["days"] == days)
    first, second = log["first"], log["second"]
    short = log.get("short", {}).get("deliveries", [])
    rows = sorted(
        first["deliveries"] + second["deliveries"] + short + [log["duplicate"]],
        key=lambda r: r["number"],
    )
    ordered = receipts(log["deploy"] + rows)
    check(ordered["count"] == log["lastBlock"], "missing transaction")
    initial = [
        r
        for r in rows
        if r["action"] not in ("duplicate",)
        and r["scope"] == baseline["scope"]
        and (r["action"] == "prepare" or r["epoch"] == 36 * days)
    ]
    check(
        len(initial) == days + 1
        and fingerprint([i["calldata"] for i in initial])
        == baseline["updateHashesSha256"],
        "different uninterrupted evidence",
    )
    success = [r for r in rows if r["action"] in ("publish", "prepare")]
    check(all(tuple(r["votes"]) == (5, 6, 6, 0) for r in success), "wrong vote totals")
    check(
        second["root"] == baseline["root"] and rows[-1]["action"] == "publish",
        "other publication",
    )
    check(
        first["deliveries"][0]["sender"] != second["deliveries"][0]["sender"],
        "same operator",
    )
    stale = [r for r in rows if r["action"] == "stale"]
    check(len(stale) == int(days == 30), "unexpected stale count")
    failed = stale + [log["duplicate"]]
    result = {
        "days": days,
        "root": second["root"],
        "baselineGas": baseline["marker"]["gas"],
        "initialEvidenceSha256": baseline["updateHashesSha256"],
        "receipts": ordered,
        "deploy": group(log["deploy"]),
        "success": group(success),
        "refused": group(failed),
        "excludingDeployment": group(rows),
        "prefix": group(first["deliveries"]),
        "lateGas": log["duplicate"]["gas"],
        "staleGas": sum(r["gas"] for r in stale),
        "replacement": group(second["deliveries"]),
        "resumed": second["resume"],
        "publications": [
            {
                "day": r["epoch"] // 36,
                "receiptSha256": r["receiptSha256"],
                "gas": r["gas"],
            }
            for r in success
            if r["action"] == "publish"
        ],
        "files": f"run-{days}.json",
        "timingMs": {
            "splitLoad": first["attempts"][0]["ms"],
            "packedLoad": second["attempts"][1]["ms"],
            "observedQuiet": log["quietMs"],
            "firstWorker": first["wallMs"],
            "replacementFirstReceipt": second["firstReceiptMs"],
            "replacementWall": second["wallMs"],
            "interruptionToFirstReceipt": round(
                log["delayToFallbackLaunchMs"] + second["firstReceiptMs"], 3
            ),
            "currentCheck": log["retry"]["wallMs"],
        },
    }
    if days == 30:
        cold = initial[7:-1]
        cached = [
            r
            for r in success
            if r["action"] == "prepare" and r["scope"] != baseline["scope"]
        ]
        check(
            len(cold) == len(cached) == 23
            and [r["epoch"] for r in cold] == [r["epoch"] for r in cached],
            "unexpected replacement route",
        )
        check(
            cached[0]["old"] == 288 * 7 and cached[0]["epoch"] == 285,
            "wrong restart day",
        )
        (event,) = second["events"]
        check(
            event["firstNewDay"] == 8
            and event["cached"] == 23
            and event["retagRefused"],
            "stale steps",
        )
        check(
            log["short"]["root"] == ref["shorter"]["marker"]["shortRoot"]
            and group(success)["gas"] == ref["shorter"]["marker"]["gas"]
            and group(success)["bytes"] == ref["shorter"]["marker"]["size"],
            "other interruption evidence",
        )
        result.update(
            firstPassDays8to30=group(cold),
            repeatDays8to30=group(cached),
            replan=event,
            interim=group(short),
            noSources=log["noSources"]["status"],
        )
        result["timingMs"].update(
            noSources=log["noSources"]["wallMs"], interim=log["short"]["wallMs"]
        )
    else:
        check(
            not second["events"]
            and group(success)["gas"] == baseline["marker"]["gas"]
            and group(success)["bytes"] == baseline["marker"]["bytes"],
            "different cost after handoff",
        )
    return result
