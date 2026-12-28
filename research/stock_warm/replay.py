"""Measure publication from a common 365-day history on disposable local branches."""

import json
import shutil
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from eth_abi import decode

from reader.codec import check
from research.long_link.evidence import receipts
from research.stock_recovery.meter import Feed, save
from research.stock_recovery.run import charge, failed
from research.stock_refresh.producer import (
    DAYS,
    EXPECTED,
    ORIGIN,
    ROUTE,
    START,
    SWITCH,
    sealed,
)
from research.stock_refresh.replay import (
    BLOCK_SECONDS,
    BUILD_SECONDS,
    MIDNIGHT,
    deliver,
    frontier,
    read_reference,
    unpack,
)
from research.stock_tail.__main__ import write
from research.stock_tail.compare import compare
from research.stock_windows.reader import stock_start
from research.stock_windows.select import FIRST
from tools.r19.compact import hx
from tools.r19.compact_cost import APP, local_call, tx_record
from tools.r19.daily_cost import chain
from tools.r19.delayed_cost import fields
from tools.r19.wallet_observer import deploy

from .prepare import CUT, PRELUDE
from .window import LAGS, clocks

POINTS = tuple(START + k for k in (24, 48, 72))


def read(path):
    return json.loads(path.read_bytes())


def inputs(early, warm, references):
    jobs = read(early / str(CUT.slot) / "all.json")
    elapsed = read(early / "elapsed.json")["elapsedMs"]
    check(
        jobs["sha256"] == CUT.tip_sha256
        and jobs["slot"] == CUT.slot
        and jobs["start"] == PRELUDE
        and jobs["route"] == ROUTE
        and len(jobs["origins"]) == DAYS + 1
        and len(jobs["preparations"]) == DAYS
        and 0 < elapsed <= BUILD_SECONDS * 1000,
        "wrong or late cold plan",
    )
    compare(warm, references)
    times = read(warm / "elapsed.json")
    check(0 < times[str(START)] <= BUILD_SECONDS * 1000, "cold reader not ready")
    proposals = []
    for slot, epoch in zip(POINTS, EXPECTED, strict=True):
        folder = warm / str(slot)
        info = read(folder / "offer.json")
        packet = info["proposal"]
        s = packet["selection"]
        check(
            info["origin"] == jobs["origins"][-1]
            and s["epoch"] == epoch
            and s["supportSlot"] == slot
            and s["slot"] == epoch * 8
            and info["choices"] == [[epoch + 1, "end-of-prefix"], [epoch, "eligible"]]
            and 0 < times[str(slot)] < BLOCK_SECONDS * 1000,
            "wrong origin, opportunity or support window",
        )
        proposals.append((folder, packet))
    return jobs, proposals, {"earlyMs": elapsed, "readerMs": times}


def stage(feed, work, initial, early, jobs, original):
    check(frontier(feed) == jobs["origins"][0], "wrong starting authority")
    made = []
    for j, item in enumerate(jobs["preparations"]):
        at = PRELUDE + BUILD_SECONDS + BLOCK_SECONDS * (j + 1)
        check(item["selection"]["day"] == FIRST + j, "gap in preparation")
        if j == SWITCH:
            check(frontier(feed) == jobs["origins"][j], "different takeover authority")
        made.append(
            deliver(
                feed,
                early / str(CUT.slot),
                item,
                True,
                int(j >= SWITCH),
                at,
                initial,
                original[j],
                capture=work,
            )
        )
    check(
        frontier(feed) == jobs["origins"][-1]
        and feed.latest() == initial
        and made[-1]["timestamp"] == MIDNIGHT - 300,
        "changed head or late preparation",
    )
    return made


def preview(feed, folder, offer):
    link, row = unpack(folder, "advance.bin", offer)
    (result,) = decode([feed.output], local_call(feed.rpc, APP, feed.data(link, False)))
    check(result[:10] == fields(row), "different proposed checkpoint")
    return row


def publication(feed, work, old, initial, start, offers, lag, observer, consumer):
    folder, packet = offers[-1]
    slot = int(folder.name)
    out = work / f"{slot}-{lag}"
    (out / "transactions").mkdir(parents=True)
    at = MIDNIGHT + (slot - START) * 30 + lag
    row = preview(feed, folder, packet)
    epoch = packet["selection"]["epoch"]
    check(
        frontier(feed) == start and feed.latest() == initial, "different live authority"
    )
    published = deliver(feed, folder, packet, False, 0, at, initial, capture=out)
    check(
        feed.latest()[3] == epoch and published["sender"] != old[-1]["sender"],
        "wrong accepted state or sender",
    )
    timing = clocks(epoch, slot, row["timeMs"])[LAGS.index(lag)]
    accepted = feed.latest()
    result = None if consumer is None else consumer(observer, accepted)
    check(feed.latest() == accepted, "view changed the state")
    rejected = []
    for other, offer in offers:
        data = feed.data(unpack(other, "advance.bin", offer)[0], False)
        reason = "duplicate" if other == folder else "stale"
        rejected.append(failed(feed, out, data, ORIGIN, 1, "BadLink()", reason))
    check(
        feed.latest() == accepted and published["sha256"] == rejected[-1]["sha256"],
        "redelivery changed the state",
    )
    branch = [published, *rejected]
    return {
        "epoch": epoch,
        "root": row["root"],
        "state": row["stateCommitment"],
        "included": at,
        "support": slot,
        "delay": lag,
        "timing": timing,
        "observed": result,
        "success": charge([*old[3:], published]),
        "delivery": charge([published]),
        "refused": charge(rejected),
        "transactions": branch,
        "receipts": receipts(old + branch),
    }


def replay(
    public,
    artifacts,
    app,
    reference,
    early,
    warm,
    references,
    work,
    consumer=None,
    *,
    meter=None,
):
    check(
        not work.exists()
        and not any(
            work.is_relative_to(base)
            for base in (
                public,
                artifacts,
                app,
                reference,
                early,
                warm,
                references,
                Path(__file__).resolve().parents[2],
            )
        ),
        "fresh isolated directory required",
    )
    check(shutil.disk_usage(work.parent).free > 19.75 * 2**30, "disk reserve")
    jobs, offers, times = inputs(early, warm, references)
    original = read_reference(reference)
    _, start = stock_start(public)
    shape = SimpleNamespace(
        start=start, source=SimpleNamespace(index=SimpleNamespace(pin=CUT))
    )
    (work / "transactions").mkdir(parents=True)
    with chain(timestamp=PRELUDE - 3 * BLOCK_SECONDS) as rpc:
        rpc("anvil_setBlockTimestampInterval", BLOCK_SECONDS)
        feed = Feed(shape, rpc, artifacts)
        initial = feed.latest()
        setup = [save(rpc, work, r) for r in feed.receipts]
        observer = deploy(rpc, APP, feed.pin, app)
        tx = rpc("eth_getTransactionByHash", observer.deployment["tx"])
        receipt = rpc("eth_getTransactionReceipt", tx["hash"])
        extra = save(rpc, work, tx_record(receipt, "wallet-reader", tx["input"]))
        check(
            extra["timestamp"] == PRELUDE
            and extra["number"] == 3
            and extra["runtimeHash"] == observer.deployment["codeKeccak"],
            "unexpected application contract",
        )
        setup.append(extra)
        made = stage(feed, work, initial, early, jobs, original)
        print("prepared", len(made), made[-1]["timestamp"] - MIDNIGHT, flush=True)
        common = setup + made
        state = feed.storage()
        trials = []
        for count in range(1, len(offers) + 1):
            for lag in LAGS:
                snapshot = rpc("evm_snapshot")
                record = publication(
                    feed,
                    work,
                    common,
                    initial,
                    jobs["origins"][-1],
                    offers[:count],
                    lag,
                    observer,
                    consumer,
                )
                check(
                    rpc("evm_revert", snapshot)
                    and feed.storage() == state
                    and feed.latest() == initial
                    and int(rpc("eth_blockNumber"), 16) == len(common),
                    "lost common parent",
                )
                trials.append(record)
                print(
                    record["epoch"],
                    lag,
                    record["delivery"]["gas"],
                    record["timing"]["checkedHeadroomMs"],
                    flush=True,
                )
        # Mine optional application measurements after the reference sequence.
        # A reverted branch can still affect a simulator's later fee estimates.
        if meter is not None:
            for trial in trials:
                snapshot = rpc("evm_snapshot")
                meter(feed, trial, work)
                check(
                    rpc("evm_revert", snapshot)
                    and feed.storage() == state
                    and feed.latest() == initial
                    and int(rpc("eth_blockNumber"), 16) == len(common),
                    "meter changed the parent",
                )
        report = {
            "plan": {
                "hash": sha256(
                    (early / str(CUT.slot) / "all.json").read_bytes()
                ).hexdigest(),
                "route": ROUTE,
                "seal": CUT.tip_sha256,
                "cuts": [sealed(k).tip_sha256 for k in (START, *POINTS)],
                "lastOrigin": jobs["origins"][-1],
            },
            "times": times,
            "bootstrap": hx(feed.pin),
            "setup": charge(setup[:2]),
            "application": charge([extra]),
            "prepared": charge(made),
            "authorityState": state,
            "transactions": common,
            "receipts": receipts(common),
            "branches": trials,
        }
        write(work / "result.json", report)
        return report
