"""Relay both native endorsement timings on a fresh local Ethereum chain.

Reads only the publications of the separate synthetic delay_inputs observer.
The first copy can include old history. Receipt timestamps for that part
measure catch-up and do not represent the original delivery time.
"""

import argparse
import json
import time
from collections import Counter
from pathlib import Path

from reader.codec import check

from . import compact_delivery as stream
from .compact import hx, justified
from .compact_walk import clock
from .daily_cost import APP, chain
from .delayed import START, Builder
from .delayed_cost import PIN, WALLET, Local
from .wallet_observer import deploy

DAYS = bytes.fromhex("5c6fb5d9b882cfa9002173743ddc768e7b7ffb54426f8d3478001c47f0e63751")


def refresh(root, token, previous):
    tip = json.loads(token)
    b = Builder(root / "rows", root / "openings", limit=tip["height"])
    stream.validate(tip, b, bytes.fromhex(START), DAYS)
    if previous:
        old, prior = previous
        check(
            tip["publication"] > old["publication"]
            and tip["branch"] >= old["branch"]
            and tip["finalizedHeight"] >= old["finalizedHeight"]
            and all(b.records.get(e) == r for e, r in prior.records.items()),
            "replaced finality",
        )
        # The second ancestry proof can extend beyond E. Reuse only complete,
        # finalized transaction subtrees and never import a proposed tail.
        n = min(prior.count, old["finalizedHeight"])
        b.count = n
        b.levels = [v[: n >> i] for i, v in enumerate(prior.levels) if n >> i]
        check(all(len(v) == n >> i for i, v in enumerate(b.levels)), "incomplete subtree")
        b.cache = {k: v for k, v in prior.cache.items() if k <= n}
    stream.unchanged(root, token)
    return tip, b


def screen(tip, b, record):
    """Return wait, an explicit refusal or None. This provides no authority."""
    e = record["epoch"]
    t, rem = divmod(record["seenAtSlot"], 8)
    if record["slot"] != e * 8:
        return "skipped-selected-start"
    if rem or not e + 2 <= t <= e + 4:
        return "unsupported-realization"
    if e // 360 != t // 360:
        return "cross-day"
    if tip["slot"] // 8 < t + 1:
        return "wait"
    try:
        first, _ = b.boundary(t + 1)
        before = b.row(first["height"] - 1)
        day = 20746 + e // 360
        if first["day"] != day:
            return "cross-day"
        if not justified(before["currTargetWeight"], b.lists[day]) and tip["slot"] // 8 < t + 2:
            return "wait"
        b.plan(e)
    except ValueError as err:
        if str(err) in {
            "missing boundary",
            "unsupported boundary",
            "support crosses a day",
            "no native endorsement",
            "different parent",
        }:
            return str(err)
        raise
    return None


def _run(a, rpc, emit):
    deadline = time.monotonic() + a.seconds
    expiry = time.monotonic() + 480
    previous = feed = reader = last_token = None
    examined = last = 0
    counts = Counter()
    views = Counter()
    timing = clock(30000)
    while time.monotonic() < deadline:
        if time.monotonic() >= expiry:
            raise TimeoutError("no new native evidence")
        try:
            token = stream.published(a.stream)
            if token == last_token:
                time.sleep(0.15)
                continue
            mark = json.loads(token)
            if mark["finalizedHeight"] == 0 or mark["slot"] < 40:
                last_token = token
                continue
            if (
                previous
                and mark["slot"] // 8 == previous[0]["slot"] // 8
                and mark["branch"] == previous[0]["branch"]
            ):
                last_token = token
                continue
            captured = stream.now()
            try:
                tip, b = refresh(a.stream, token, previous)
            except (OSError, KeyError, ValueError):
                stream.unchanged(a.stream, token)
                raise
            if feed is None:
                feed = Local(b, rpc, a.artifacts)
                if a.samples:
                    reader = deploy(rpc, APP, PIN, a.artifacts)
                emit(
                    "start",
                    bootstrap=hx(PIN),
                    firstSlot=tip["slot"],
                    firstHeight=b.limit,
                    deployment=feed.receipts.copy(),
                    reader=reader.deployment if reader else None,
                )
            feed.builder = b
            for e, rec in b.records.items():
                if e <= examined:
                    continue
                day = 20746 + e // 360
                required = timing.handover(e) and feed.call("authorized", day + 1) == bytes(32)
                if not stream.due(e, last, a.spacing, required):
                    examined = e
                    continue
                if feed.call("authorized", day) == bytes(32):
                    raise ValueError("prior day has no authenticated roster handover")
                try:
                    reason = screen(tip, b, rec)
                    stream.unchanged(a.stream, token)
                except (KeyError, OSError, ValueError):
                    stream.unchanged(a.stream, token)
                    raise
                if reason == "wait":
                    break
                if reason:
                    emit("skip", epoch=e, reason=reason, published=last, slot=tip["slot"])
                    counts[reason] += 1
                    examined = e
                    continue
                timestamps = {"captured": captured, "build": stream.now()}

                def check_tip(expected=token, marks=timestamps):
                    stream.unchanged(a.stream, expected)
                    marks["ready"] = stream.now()

                seat = int(a.switch_at <= e < a.return_at)
                try:
                    _, tx = feed.advance(e, seat, before_send=check_tip)
                except (OSError, KeyError, ValueError):
                    if "ready" not in timestamps:
                        stream.unchanged(a.stream, token)
                    raise
                timestamps["receiptChecked"] = stream.now()
                last = examined = e
                query = stream.observation(reader, a.samples, a.openings, WALLET, b, e) if reader else None
                if query:
                    views[query["status"]] += 1
                emit(
                    "accepted",
                    epoch=e,
                    seat=seat,
                    transaction=tx,
                    query=query,
                    clocks=timestamps,
                    required=required,
                    publication=tip["publication"],
                    branch=tip["branch"],
                    height=b.limit,
                    headerSlot=tip["slot"],
                    nativeEpoch=tip["finalizedEpoch"],
                    finalHeight=tip["finalizedHeight"],
                    seenAt=rec["seenAtHeight"],
                )
            previous = tip, b
            last_token = token
            expiry = time.monotonic() + 480
            if tip["finalizedEpoch"] >= a.terminal:
                check(last > 0 and last == feed.latest()[3], "no accepted block")
                costs = feed.receipts[2:]
                return {
                    "bootstrap": hx(PIN),
                    "checkpoint": last,
                    "height": feed.old,
                    "root": costs[-1]["root"],
                    "nativeEpoch": tip["finalizedEpoch"],
                    "inspected": examined,
                    "accepted": len(costs),
                    "gas": sum(x["gas"] for x in costs),
                    "bytes": sum(x["size"] for x in costs),
                    "observations": dict(views),
                    "refused": dict(counts),
                    "receipts": feed.receipts,
                }
        except stream.Updating:
            time.sleep(0.15)
    raise TimeoutError("observation time exhausted")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stream", type=Path)
    p.add_argument("artifacts", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--terminal", type=int, required=True)
    p.add_argument("--spacing", type=int, default=4)
    p.add_argument("--switch-at", type=int, default=86)
    p.add_argument("--return-at", type=int, default=2879)
    p.add_argument("--seconds", type=int, default=50000)
    p.add_argument("--samples", type=Path)
    p.add_argument("--openings", type=Path)
    a = p.parse_args()
    check(
        min(a.terminal, a.spacing, a.switch_at, a.seconds) > 0 and a.return_at > a.switch_at, "bad settings"
    )
    check(bool(a.samples) == bool(a.openings), "incomplete observation")
    a.output.mkdir(parents=True, exist_ok=False)

    def emit(kind, **fields):
        item = dict(event=kind, at=stream.now(), **fields)
        with (a.output / "timeline.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(item, separators=(",", ":")) + "\n")
        print(
            item["at"],
            kind,
            fields.get("epoch", ""),
            fields.get("seat", ""),
            fields.get("reason", ""),
            flush=True,
        )

    with chain() as rpc:
        result = _run(a, rpc, emit)
    with (a.output / "verified.json").open("x", encoding="utf-8") as f:
        json.dump(result, f)
    print("complete", result["height"], result["accepted"], result["gas"], flush=True)


if __name__ == "__main__":
    main()
