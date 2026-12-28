"""Follow a public synthetic archive and deliver immediate compact links to local Prague.

The native reader publishes the verified finalized prefix and a separate
tentative tail. An application only sees the earlier E, after checking the
later T and its signed endorsement. This experiment never accepts a remote
RPC address or wallet. Use a new output directory for every local run.
"""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import time

from reader.codec import check
from . import native_relay as wire
from .compact import Builder, hx
from .compact_cost import Local
from .compact_walk import clock, refusal
from .daily_cost import APP, chain
from .sepolia import raw


class Updating(Exception):
    """The reader is replacing its proposed suffix."""


def now():
    return time.time_ns() // 1_000_000


def published(root):
    if (root / "publishing").exists() or not (root / "tip.json").is_file():
        raise Updating()
    try:
        token = (root / "tip.json").read_bytes()
    except (FileNotFoundError, PermissionError) as error:
        raise Updating() from error
    if (root / "publishing").exists():
        raise Updating()
    return token


def unchanged(root, token):
    if published(root) != token:
        raise Updating()


def digest(path, expected):
    data = path.read_bytes()
    check(sha256(data).digest() == raw(expected), "different file digest")
    return data


def validate(tip, b, starting, days):
    check(tip["schema"] == "6529.compact-stream.v1" and tip["name"] == b.profile["name"]
          and tip["slotMs"] == b.slot_ms and wire.pin(b.start) == starting
          and raw(tip["daysSha256"]) == days and raw(tip["network"]) == b.start[-1][0]
          and raw(tip["genesis"]) == b.start[2] and raw(tip["releaseSha256"]) == b.start[3],
          "stream configuration mismatch")
    check(0 < tip["finalizedHeight"] <= tip["height"] <= tip["slot"]
          and tip["tentativeFromHeight"] == tip["finalizedHeight"] + 1
          and tip["tentativeThroughHeight"] == tip["height"]
          and tip["finalizedHeight"] <= tip["seenAtHeight"] <= tip["height"]
          and tip["finalizedSlot"] <= tip["seenAtSlot"] <= tip["slot"], "wrong window")
    digest(b.data / "profile.json", tip["profileSha256"])
    lists = json.loads(digest(b.data / "rosters.json", tip["rostersSha256"]))
    check(len(lists) == len(b.lists) and all(b.lists[r["day"]] == r for r in lists), "roster order")
    rows = digest(b.data / "records.jsonl", tip["recordsSha256"]).splitlines()
    check(len(rows) == len(b.records) == tip["observedRecords"] > 0, "checkpoint count")
    epoch, height = 0, 0
    for key, record in zip(b.records, rows, strict=True):
        r = b.records[key]
        check(r == json.loads(record) and r["epoch"] > epoch and r["height"] >= height,
              "checkpoint order")
        epoch, height = r["epoch"], r["height"]
    check(epoch == tip["finalizedEpoch"] and height == tip["finalizedHeight"]
          and r["slot"] == tip["finalizedSlot"] and r["root"] == tip["finalizedRoot"]
          and r["seenAtHeight"] == tip["seenAtHeight"] and r["seenAtSlot"] == tip["seenAtSlot"]
          and raw(r["recordSha256"]) == raw(tip["recordSha256"]), "wrong last record")
    digest(b.data / "record.bin", tip["recordSha256"])
    for h, slot, root in ((height, r["slot"], r["root"]), (tip["height"], tip["slot"], tip["head"])):
        row = b.row(h)
        check(row["slot"] == slot and row["root"] == root and raw(row["network"]) == b.start[-1][0],
              "mismatched endpoint")


def load_builder(root, token, pin, days, slot_ms, prior):
    tip = json.loads(token)
    b = Builder(root / "rows", root / "openings", slot_ms=slot_ms)
    validate(tip, b, pin, days)
    if prior is not None:
        old, previous = prior
        check(tip["publication"] > old["publication"] and tip["branch"] >= old["branch"]
              and tip["finalizedHeight"] >= old["finalizedHeight"]
              and all(b.records.get(e) == r for e, r in previous.records.items()), "replaced finalized prefix")
        # Reuse transaction subtrees through already finalized heights only.
        # Never retain a cached unfinalized row from the earlier publication.
        check(previous.count <= old["finalizedHeight"], "mutable history")
        b.levels = [list(level) for level in previous.levels]
        b.count = previous.count
        b.cache.update({h: r for h, r in previous.cache.items() if h <= old["finalizedHeight"]})
    unchanged(root, token)
    return tip, b


def screen(b, tip, record):
    """No proposed header is used as an application checkpoint."""
    e = record["epoch"]
    target, end = e + 2, e + 3
    check(record["height"] <= tip["finalizedHeight"] and record["seenAtHeight"] <= tip["height"]
          and end * 8 <= tip["slot"], "premature publication")
    first, exact = {}, {}
    for height in range(record["height"], min(tip["height"], record["height"] + 25) + 1):
        row = b.row(height)
        if row["epoch"] >= target:
            first.setdefault(row["epoch"], row)
            if row["slot"] == 8 * row["epoch"]:
                exact[row["epoch"]] = row
        if row["slot"] >= 8 * end:
            break
    return refusal(b, record, first, exact)


def due(e, last, every, needs_handover):
    return e >= 2 and e > last and (last == 0 or e >= last + every or needs_handover)


def observation(reader, folder, openings, wallet, b, e):
    f = folder / f"{e}.json"
    if not f.exists():
        return {"status": "missing-sample"}
    sample = json.loads(f.read_bytes())
    record = b.records[e]
    check(sha256(raw(sample["record"])).digest() == raw(record["recordSha256"]), "changed claim")
    if not any(p["key"] == "0x0001" and p["member"] for p in sample["proofs"]):
        return {"status": "no-applied-cycle"}
    if not any(p["key"].startswith("0x0d03") and p["member"] for p in sample["proofs"]):
        return {"status": "no-day-opening"}
    view = reader.view(sample, openings, wallet, raw(record["root"]))
    check(view["height"] == record["height"] and view["epoch"] == e
          and raw(view["recordSha256"]) == raw(record["recordSha256"]), "different TDH record")
    return dict(status="verified", **view)


def run(a, rpc, emit):
    root = a.stream
    cadence = clock(a.slot_ms)
    previous, feed, reader = None, None, None
    last = examined = 0
    last_token = None
    deadline = time.monotonic() + a.seconds
    refused = Counter()
    samples = Counter()
    deadline_progress = time.monotonic() + a.timeout
    while time.monotonic() < deadline:
        if time.monotonic() > deadline_progress:
            raise TimeoutError("no advancing compact publication")
        try:
            token = published(root)
            if token == last_token:
                time.sleep(0.12)
                continue
            marker = json.loads(token)
            if marker["finalizedHeight"] == 0 or marker["slot"] < 40:
                last_token = token
                continue
            mature = min(marker["finalizedEpoch"], marker["slot"] // 8 - 3)
            done = marker["finalizedEpoch"] >= a.terminal
            if not done and mature <= examined:
                last_token = token
                continue
            captured = now()
            try:
                tip, b = load_builder(root, token, a.bootstrap, a.days_digest, a.slot_ms, previous)
            except (OSError, KeyError, ValueError):
                unchanged(root, token)
                raise
            if feed is None:
                feed = Local(b, rpc, 0, a.artifacts)
                if a.samples:
                    from .wallet_observer import deploy

                    reader = deploy(rpc, APP, feed.pin, a.artifacts)
                emit("start", source=tip["name"], bootstrap=hx(feed.pin), signedStart=hx(a.bootstrap),
                     firstPublication=tip["publication"], firstObserved=tip["height"], slotMs=b.slot_ms,
                     deployment=feed.receipts.copy(), reader=reader.deployment if reader else None)
            feed.builder = b
            for e, record in b.records.items():
                if e <= examined or e > mature:
                    continue
                day = wire.FIRST_DAY + e // cadence.epochs
                required = cadence.handover(e) and feed.call("authorized", day + 1) == bytes(32)
                if not due(e, last, a.spacing, required):
                    examined = e
                    continue
                if feed.call("authorized", day) == bytes(32):
                    raise ValueError(f"no prior verified handover for day {day}")
                try:
                    reason = screen(b, tip, record)
                    unchanged(root, token)
                except (OSError, KeyError, ValueError):
                    unchanged(root, token)
                    raise
                if reason:
                    refused[reason] += 1
                    emit("skip", epoch=e, reason=reason, published=last, observed=tip["height"])
                    examined = e
                    continue
                sender = int(e >= a.switch_at)
                times = {"captured": captured, "build": now()}

                def guard():
                    unchanged(root, token)
                    times["ready"] = now()

                try:
                    feed.advance([e], sender, before_send=guard)
                except (OSError, KeyError, ValueError):
                    if "ready" not in times:
                        unchanged(root, token)
                    raise
                times["receiptChecked"] = now()
                tx = feed.receipts[-1]
                check(tx["end"] == record["height"] and tx["root"] == record["root"]
                      and feed.latest()[3] == e and tip["finalizedEpoch"] >= e, "different accepted endpoint")
                last = examined = e
                claim = observation(reader, a.samples, a.openings, a.wallet, b, e) if reader else None
                if claim:
                    samples[claim["status"]] += 1
                emit("accepted", query=claim, epoch=e, seat=sender, required=required, transaction=tx,
                     clocks=times, publication=tip["publication"], branch=tip["branch"], height=tip["height"],
                     seenAt=record["seenAtHeight"], nativeEpoch=tip["finalizedEpoch"],
                     finalHeight=tip["finalizedHeight"], headerSlot=tip["slot"])
            previous = tip, b
            examined = max(examined, mature)
            deadline_progress = time.monotonic() + a.timeout
            if done:
                check(last > 0 and last == feed.latest()[3], "no accepted state")
                costs = feed.receipts[2:]
                return dict(source=tip["name"], checkpoint=last, height=feed.old, accepted=len(costs),
                            nativeEpoch=tip["finalizedEpoch"], inspected=examined, root=costs[-1]["root"],
                            observations=dict(samples), refused=dict(refused), bytes=sum(r["size"] for r in costs),
                            gas=sum(r["gas"] for r in costs), bootstrap=hx(feed.pin), slotMs=b.slot_ms,
                            receipts=feed.receipts, totalGas=sum(r["gas"] for r in feed.receipts),
                            totalSize=sum(r["size"] for r in feed.receipts))
            last_token = token
        except Updating:
            time.sleep(0.12)
    raise TimeoutError("observation limit reached")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stream", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bootstrap", type=raw, required=True)
    parser.add_argument("--days-digest", type=raw, required=True)
    parser.add_argument("--under", dest="artifacts", type=Path, default=Path("work/foundry-out"))
    parser.add_argument("--terminal", required=True, type=int)
    parser.add_argument("--switch-at", required=True, type=int)
    parser.add_argument("--spacing", type=int, default=4)
    parser.add_argument("--slot-ms", type=int, choices=wire.SLOT_MS, default=wire.DEFAULT_SLOT_MS)
    parser.add_argument("--seconds", type=int, default=54000)
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument("--samples", type=Path)
    parser.add_argument("--openings", type=Path)
    parser.add_argument("--wallet", type=raw)
    a = parser.parse_args()
    check(len(a.bootstrap) == 32 and len(a.days_digest) == 32 and min(
        a.terminal, a.spacing, a.switch_at, a.timeout, a.seconds) > 0, "invalid observation parameters")
    check((a.samples is None and a.openings is None and a.wallet is None)
          or (a.samples and a.openings and a.wallet and len(a.wallet) == 20), "incomplete observation")
    a.output.mkdir(parents=True, exist_ok=False)

    def emit(kind, **kw):
        item = dict(event=kind, at=now(), **kw)
        with (a.output / "timeline.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(item, separators=(",", ":")) + "\n")
        print(item["at"], kind, kw.get("epoch", ""), kw.get("seat", ""), kw.get("reason", ""), flush=True)

    with chain() as rpc:
        result = run(a, rpc, emit)
    with (a.output / "verified.json").open("x", encoding="utf-8") as f:
        json.dump(result, f)
    print("complete", result["height"], result["accepted"], result["gas"], flush=True)


if __name__ == "__main__":
    main()
