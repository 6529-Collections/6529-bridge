"""Recover a publication plan from the public destination and isolated native readers."""

import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from eth_abi import decode

from reader.codec import check
from research.long_link.evidence import receipts
from research.stock_recovery.builder import LINK, encode_link
from research.stock_recovery.meter import NONE, Feed, confirm, save
from research.stock_recovery.run import charge, failed
from research.stock_small.archive import Archive
from research.stock_windows.reader import stock_start
from research.stock_windows.select import FIRST, ZERO
from tools.r19.compact import hx
from tools.r19.compact_cost import APP, local_call, send_update, tx_record
from tools.r19.daily_cost import chain
from tools.r19.delayed_cost import fields
from tools.r19.sepolia import raw

from .producer import DAYS, EXPECTED, ORIGIN, ROUTE, SLICES, SLOTS, START

YEAR_REPORT = "3454f98344215055b6c7779c334363656896391c774090ecd97f88b94acaaef8"
MIDNIGHT = 1823990400
BUILD_SECONDS = 120
BLOCK_SECONDS = 12
FINALITY_MS = 1_049_743


def frontier(feed):
    """Look up the last consecutive day from the contract, without a saved cursor."""
    low, high = FIRST, ORIGIN + 1
    check(
        feed.origin(low) != NONE and feed.origin(high) == NONE,
        "unrecognized deployment window",
    )
    while high - low > 1:
        mid = (high + low) // 2
        if feed.origin(mid) == NONE:
            high = mid
        else:
            low = mid
    root, height, epoch = feed.origin(low)
    auth = feed.call("authorized", low)
    check(
        auth != ZERO
        and feed.call("authorized", high) == ZERO
        and feed.latest()[5] == 0,
        "unexpected publication",
    )
    return {
        "day": low,
        "root": hx(root),
        "height": height,
        "epoch": epoch,
        "authorized": hx(auth),
        "accepted": hx(feed.latest()[1]),
    }


def refresh(feed, slot, public, work):
    start = frontier(feed)
    request = work / f"origin-{slot}.json"
    path = work / str(slot)
    with request.open("x", encoding="utf8") as out:
        json.dump(start, out, sort_keys=True)
    t = perf_counter()
    # Inherit the noninteractive runner. No endpoint, caller identity, other agent's plan or index.
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "research.stock_refresh.producer",
        str(public),
        str(path),
        str(slot),
        str(request),
    ]
    subprocess.run(cmd, stdin=subprocess.DEVNULL, check=True, timeout=600)
    elapsed = round((perf_counter() - t) * 1000)
    info = json.loads((path / "offer.json").read_bytes())
    begin, end = SLICES[slot]
    check(
        start == info["begin"] == frontier(feed)
        and start["day"] == FIRST + begin
        and info["tip"] == slot
        and info["pin"] == SLOTS[slot]
        and info["route"] == ROUTE
        and len(info["preparations"]) == end - begin,
        "changed source or destination",
    )
    info["elapsedMs"] = elapsed
    return info


def unpack(work, name, entry):
    data = (work / name).read_bytes()
    check(
        len(data) == entry["length"] and sha256(data).hexdigest() == entry["sha256"],
        "payload drift",
    )
    (link,) = decode([LINK], data)
    check(data == encode_link(link), "noncanonical link")
    return link, Archive.row(link, entry["selection"])


def deliver(v, path, entry, stage, seat, at, initial, expected=None, *, capture=None):
    item = entry["selection"]
    action = "prepare" if stage else "advance"
    filename = f"prepare-{item['day'] - FIRST}.bin" if stage else "advance.bin"
    link, row = unpack(path, filename, entry)
    data = v.data(link, stage)
    check(
        len(raw(data)) <= 125000
        and row["timeMs"] <= 1000 * at
        and item["supportSlot"] <= int(path.name),
        "unavailable checkpoint",
    )
    if expected is not None:
        check(
            stage
            and expected["action"] == action
            and expected["status"] == 1
            and sha256(raw(data)).hexdigest() == expected["sha256"]
            and expected["epoch"] == item["epoch"],
            "different preparations",
        )
    v.rpc("evm_setNextBlockTimestamp", at)
    preview, receipt = send_update(v.rpc, data, seat)
    detail = tx_record(receipt, action, data)
    confirm(v, row, item, receipt, preview, detail, stage, initial)
    detail.update(
        epoch=item["epoch"], day=item["day"], seat=seat, headerSlot=item["slot"]
    )
    result = save(v.rpc, path.parent if capture is None else capture, detail)
    check(
        result["timestamp"] == at
        and (expected is None or expected["gas"] == result["gas"]),
        "time or gas mismatch",
    )
    return result


def read_reference(path):
    report = (path / "run.json").read_bytes()
    check(sha256(report).hexdigest() == YEAR_REPORT, "unexpected year reference")
    old = json.loads(report)
    check(
        old["days"] == DAYS
        and old["terminal"]["epoch"] == START // 8
        and old["receipts"] == receipts(old["transactions"]),
        "wrong year",
    )
    paid = [r for r in old["transactions"] if r["action"] == "prepare"]
    check(
        len(paid) == DAYS and all(r["status"] == 1 for r in paid),
        "missing original preparations",
    )
    return paid


def projected(native_ms, included):
    age_ms = included * 1000 - native_ms
    check(age_ms >= 0, "future checkpoint")
    upon_read = age_ms + FINALITY_MS
    return {
        "ageAtInclusionMs": age_ms,
        "ageAtObservationMs": upon_read,
        "withinMinutes": {str(n): upon_read <= n * 60000 for n in (30, 45, 60, 120)},
    }


def preview_publications(feed, selected, offers, at):
    digest = feed.storage()
    choices = []
    for path, entry in offers:
        link, row = unpack(path, "advance.bin", entry)
        epoch = entry["selection"]["epoch"]
        check(
            EXPECTED[epoch] == entry["sha256"]
            and entry["selection"]["supportSlot"] <= int(path.name),
            "unmatched candidate",
        )
        data = feed.data(link, False)
        raw_result = local_call(feed.rpc, APP, data)
        (result,) = decode([feed.output], raw_result)
        check(result[:10] == fields(row), "invalid read only result")
        choices.append(
            {
                "epoch": epoch,
                "root": hx(result[1]),
                "stateRoot": hx(result[2]),
                "inputSha256": entry["sha256"],
                "timeMs": row["timeMs"],
                **projected(row["timeMs"], at),
            }
        )
    check(
        feed.storage() == digest
        and len(choices) == 3
        and [c["epoch"] for c in choices] == list(EXPECTED)
        and selected == choices[-1]["epoch"],
        "unexpected candidates",
    )
    return choices


def replay(public, artifacts, reference, work):
    check(
        not work.exists()
        and not any(
            work.is_relative_to(base)
            for base in (
                public,
                artifacts,
                reference,
                Path(__file__).resolve().parents[2],
            )
        ),
        "fresh private directory required",
    )
    (work / "transactions").mkdir(parents=True)
    _, start = stock_start(public)
    shape = SimpleNamespace(
        start=start,
        source=SimpleNamespace(index=SimpleNamespace(pin=SimpleNamespace(profile="y"))),
    )
    # This comparison is only an output check. No reader receives the original year report.
    original = read_reference(reference)
    first = min(SLOTS)
    prelude = MIDNIGHT + (first - START) * 30
    with chain(timestamp=prelude - 2 * BLOCK_SECONDS) as rpc:
        rpc("anvil_setBlockTimestampInterval", BLOCK_SECONDS)
        feed = Feed(shape, rpc, artifacts)
        initial = feed.latest()
        deploy = [save(rpc, work, r) for r in feed.receipts]
        check(deploy[-1]["timestamp"] == prelude, "unexpected lab clock")
        prepared, sessions, offers = [], [], []
        last_at = prelude
        for worker, (slot, (begin, end)) in enumerate(SLICES.items()):
            info = refresh(feed, slot, public, work)
            path = work / str(slot)
            first_data = MIDNIGHT + (slot - START) * 30
            check(
                last_at <= first_data and info["elapsedMs"] <= BUILD_SECONDS * 1000,
                "read budget exceeded",
            )
            last_at = first_data + BUILD_SECONDS
            seat = worker % 2
            if info["proposal"]:
                entry = info["proposal"]
                offers.append((path, entry))
                # Even a correct proposal cannot jump over any missing authority.
                link, _ = unpack(path, "advance.bin", entry)
                feed.refuse(feed.data(link, False), "BadRoster()", seat)
            for j, entry in enumerate(info["preparations"], begin):
                check(
                    len(prepared) == j and entry["selection"]["day"] == FIRST + j,
                    "skipped authority",
                )
                last_at += BLOCK_SECONDS
                prepared.append(
                    deliver(
                        feed, path, entry, True, seat, last_at, initial, original[j]
                    )
                )
            check(
                info["end"] == frontier(feed) and feed.latest() == initial,
                "premature publication",
            )
            sessions.append({k: v for k, v in info.items() if k != "preparations"})
            print(slot, end, "unchanged checkpoint", last_at - MIDNIGHT, flush=True)
        check(
            len(prepared) == DAYS and frontier(feed)["day"] == ORIGIN,
            "incomplete route",
        )
        at = last_at + BLOCK_SECONDS
        path, entry = offers[-1]
        choices = preview_publications(feed, entry["selection"]["epoch"], offers, at)
        publication = deliver(feed, path, entry, False, 1, at, initial)
        check(feed.latest()[3] == choices[-1]["epoch"], "wrong publication")
        refusals = []
        for i, (origin, offer) in enumerate(offers):
            data = feed.data(unpack(origin, "advance.bin", offer)[0], False)
            loss = failed(
                feed,
                work,
                data,
                ORIGIN,
                0,
                "BadLink()",
                "stale" if i < 2 else "duplicate",
            )
            refusals.append(loss)
        transactions = deploy + prepared + [publication] + refusals
        report = {
            "sessions": sessions,
            "setup": charge(deploy),
            "preparations": charge(prepared),
            "publication": charge([publication]),
            "success": charge(prepared + [publication]),
            "refused": charge(refusals),
            "choices": choices,
            "timestamp": at,
            "bootstrap": hx(feed.pin),
            "acceptedEpoch": feed.latest()[3],
            "acceptedHeight": feed.latest()[5],
            "receipts": receipts(transactions),
            "transactions": transactions,
        }
        with (work / "evidence.json").open("x", encoding="utf8", newline="\n") as out:
            json.dump(report, out, sort_keys=True, indent=2)
            out.write("\n")
        return report
