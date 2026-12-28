"""Readers for pinned local receipt reports. No live publications or RPC."""

from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json

from tools.r19 import delayed_summary

TRIAL_SHA = "364dd19e200e5d17206ec3dd13f2f10d4e3c59d1fc9bcda9da97de63dde9359b"
PAID_SHA = "ce257b7d380fd304a1088f8b2af115a459e8a5af69ddf28c8b3ae82c0ec58632"
FORK_REVISION = "16898000911c1e3caa57be08509536c10ae92d3e"
T0_MS = 20746 * 86_400_000


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sealed(path, digest):
    check(len(digest) == 64, "supply the complete SHA-256 of a closed file")
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest.lower(), "different snapshot")
    return data


def us(ms):
    value = Decimal(str(ms)) * 1000
    check(value.is_finite() and value >= 0 and value == int(value), "invalid millisecond timing")
    return int(value)


def load_records(data, through):
    rows = [json.loads(line) for line in data.splitlines()]
    e = height = seen = slot = 0
    for row in rows:
        check(e < row["epoch"] and height < row["height"] <= row["slot"]
              and slot < row["slot"] <= row["epoch"] * 8 < row["seenAtSlot"] <= through
              and seen < row["seenAtSlot"] and row["height"] < row["seenAtHeight"] <= row["seenAtSlot"],
              "inconsistent closed record order")
        e, height, seen, slot = row["epoch"], row["height"], row["seenAtSlot"], row["slot"]
    check(rows, "empty records")
    return {r["epoch"]: r for r in rows}


def audit(tx, record, start):
    check(tx["action"] == "advance" and tx["start"] == start < tx["end"] == record["height"]
          and tx["root"] == record["root"] and tx["epoch"] * 8 == record["slot"]
          and tx["targetEpoch"] * 8 == record["seenAtSlot"] and tx["target"] == record["seenAtHeight"]
          and 2 <= tx["targetEpoch"] - tx["epoch"] <= 4
          and 1 <= tx["supportEpoch"] - tx["targetEpoch"] <= 2
          and tx["supportSlot"] // 8 == tx["supportEpoch"]
          and tx["supportSlot"] // 2880 == record["slot"] // 2880
          and 0 < tx["weight"] <= tx["active"] and tx["size"] == tx["proofBytes"] + 68
          and 0 < tx["nonzero"] <= tx["size"] and tx["gas"] > 0, "record and receipt disagree")
    us(tx["buildMs"])
    us(tx["submitMs"])


def pairs(results, records, bootstrap):
    """Check two independent, cold-start, direct/paid pairs."""
    rows = []
    for epoch in (86, 87):
        direct, paid = (results[f"{route}-{epoch}"] for route in ("direct", "paid"))
        target = direct["target"]
        record = records[epoch]
        check(paid["bootstrap"] == direct["bootstrap"] == bootstrap and target == paid["target"]
              and target["height"] == record["height"] and target["block_root"] == record["root"]
              and target["native_time_ms"] == T0_MS + record["slot"] * 30_000
              and int(direct["creditedWei"]) == 0 and int(paid["creditedWei"]) == 50 * 10**15,
              "unmatched direct and paid targets")
        rows.append(dict(epoch=epoch, direct_gas=direct["gas"], paid_gas=paid["gas"],
                         wrapper_gas=paid["gas"] - direct["gas"], wrapper_bytes=paid["inputBytes"] - direct["inputBytes"],
                         credited_wei=int(paid["creditedWei"]), paid_charge_wei=int(paid["charge"]),
                         net_before_withdrawal_wei=int(paid["net"])))
    return rows


def closed(trial, records_path, paid_path):
    report = json.loads(sealed(trial, TRIAL_SHA))
    fixture = json.loads(delayed_summary.SUMMARY.read_bytes())
    prefix = dict(pin=fixture["prefixSha256"], historySha256="0x" + fixture["historySha256"],
                  recordList=fixture["recordsSha256"], actualSlot=900, slotMs=30000, height=860)
    check(delayed_summary.summarize(prefix, report) == fixture, "different stable measurements")
    records = load_records(sealed(records_path, fixture["recordsSha256"]), 900)
    previous = 0
    for row, repeated in zip(report["updates"], report["repeats"], strict=True):
        audit(row, records[row["epoch"]], previous)
        row["lossGas"] = repeated["gas"]
        previous = row["end"]
    paired = json.loads(sealed(paid_path, PAID_SHA))
    comparisons = pairs(paired["results"], records, report["bootstrap"])
    cold_extra = comparisons[1]["direct_gas"] - report["updates"][1]["gas"]
    check(cold_extra > 0, "expected costlier cold start")
    return dict(through=900, updates=report["updates"], records=records,
                deployments=report["deployments"], reader=report["reader"]["gas"],
                pairs=comparisons, cold_extra=cold_extra)


def snapshot(blob, records, through):
    """Analyze a sealed copy of delayed_delivery's log. Ignore uncommitted tail work."""
    items = [json.loads(line) for line in blob.splitlines()]
    check(items and items[0]["event"] == "start" and 0 < through <= 18 * 2880, "missing stream header")
    header = items[0]
    check(header["bootstrap"] == json.loads(delayed_summary.SUMMARY.read_bytes())["bootstrap"],
          "different delayed verifier")
    updates, skips, seen, observations = [], Counter(), set(), 0
    previous = last_epoch = 0
    for item in items[1:]:
        if item["event"] == "skip":
            check(item["slot"] <= through, "skip outside snapshot")
            skips[item["reason"]] += 1
            continue
        check(item["event"] == "accepted", "unsupported event")
        tx = item["transaction"]
        epoch = item["epoch"]
        check(last_epoch < epoch == tx["epoch"] and epoch in records and tx["tx"] not in seen
              and tx["supportSlot"] <= item["headerSlot"] <= through and tx["target"] == item["seenAt"],
              "inconsistent accepted event")
        audit(tx, records[epoch], previous)
        tx["observedSlot"] = item["headerSlot"]
        tx["seat"] = item["seat"]
        tx["required"] = item.get("required")
        tx["clocks"] = item.get("clocks")
        seen.add(tx["tx"])
        query = item.get("query")
        if query and query["status"] == "verified":
            check(query["root"] == tx["root"] and query["height"] == tx["end"]
                  and query["nativeMs"] == T0_MS + 240000 * epoch
                  and query["destinationHash"] == tx["block"], "different application query")
            tx["claimEstimate"] = query["gasEstimate"]
        observations += int(bool(query and query["status"] == "verified"))
        updates.append(tx)
        previous, last_epoch = tx["end"], epoch
    check(updates, "no accepted updates")
    return dict(through=through, updates=updates, records=records, deployments=header["deployment"],
                first_slot=header.get("firstSlot"),
                reader=(header.get("reader") or {}).get("gas"), skips=dict(skips), observations=observations)


def fork_totals(data, report):
    """A separate comparison of the same twenty calls. No paid fork evidence."""
    check(report["fork"] == "amsterdam" and report["revision"] == FORK_REVISION
          and report["sourceSha256"] == TRIAL_SHA
          and report["bootstrap"] == json.loads(delayed_summary.SUMMARY.read_bytes())["bootstrap"],
          "different fork trial")
    rows = report["rows"]
    check(len(rows) == 2 * len(data["updates"]), "incomplete fee comparison")
    gas, high = Counter(), []
    for i, row in enumerate(rows):
        tx = data["updates"][i // 2]
        action = "advance" if i % 2 == 0 else "duplicate"
        check(row["action"] == action and all(tx[k] == row[k] for k in
              ("epoch", "root", "calldata", "size", "nonzero"))
              and type(row["gas"]) is int and 0 < row["gas"] <= row["limit"], "different fork inputs")
        gas[action] += row["gas"]
        if row["limit"] > 16_000_000:
            high.append(tx["epoch"])
    return dict(fork=report["fork"], revision=FORK_REVISION, direct_gas=gas["advance"],
                duplicate_gas=gas["duplicate"], higher_limit=high)
