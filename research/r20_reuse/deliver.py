"""Check the authorized action on fresh, disposable local Ethereum chains.

The direct and atomic paths consume the same proposal from the earlier
root. The full replay consumes it from the later one. No example opens
a privileged path or trusts a sender. All sessions use the same source.
"""

import argparse
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, u
from research.r20 import atomic, local
from research.r20.day_one import report, totals
from research.r20.model import OBS, START, STEP, ZERO, commitment
from research.r20_compact import replay as compact
from research.r20_native import action as signed
from research.r20_native import replay as full
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata, raw
from tools.r19.shs_cost import Lab

from . import outbound as src
from . import result
from .replay import NAME, REUSED, deploy, table
from .tables import columns
from .walk import Walk

PLAN = "PairHandover"


def clock(lab, slot):
    local.advance_time(lab.rpc, (START + slot * STEP) // 1000 + 60)


def install(lab, source, version, artifacts, readers):
    trusted = local.origin(
        lab, source, src.PIN, src.NETWORK_ID, src.SCHEDULE, verifier_version=version
    )
    lab.out = artifacts
    local.deploy_receiver(lab, trusted, artifacts)
    if version == 24:
        result.install(lab, source, src.PIN, readers)
    lab.push(result.HISTORICAL, "constructor", trusted)
    lab.push(PLAN, "constructor", trusted, START, STEP, 79200000)


def proof_for(paths, slot, action):
    return paths[slot][hx(action.key)]


def plan_for(lab, loaded, previous, reuse):
    day = src.DAY
    paths = loaded[5][src.FIX]
    rows = loaded[3][day]
    meta, weights = columns(rows)
    plan, roster = (
        paths[hx(bytes.fromhex(tag) + u(day, 4))] for tag in ("0c29", "0c17")
    )
    check(
        previous[0][4] == src.FIX and previous[1] == 5752 and previous[2] < 5760,
        "late predecessor",
    )
    local.open_plan(
        lab, previous, day, plan, roster, meta, contract=PLAN, getter="pairTable"
    )
    old, new = decode(["bytes32", "bytes32"], lab.call(PLAN, "pairRoots", day))
    check(
        (old, new) == (previous[3], loaded[4][5759][1][11])
        and old != new
        and meta[2:] == (6, 138648, 138648, 0),
        "different transition",
    )
    if not reuse:
        return
    check(
        lab.call(NAME, "authorized", day) == new
        and lab.call(NAME, "table", day) == ZERO * 6,
        "missing authorization",
    )
    previous_rows = columns(loaded[3][day - 1])[1]
    check(previous_rows != weights, "weights unchanged")
    lab.push(
        NAME, "reuse", plan, roster, previous_rows, seat=1, refused="InvalidWeights()"
    )
    check(lab.call(NAME, "table", day) == ZERO * 6, "changed after refusal")
    _, (event,) = lab.push(NAME, "reuse", plan, roster, weights, seat=2, preview=1)
    check(
        event["topics"] == [REUSED, hx(u(day, 32)), hx(new), hx(meta[0])]
        and raw(event["data"]) == u(day - 1, 32)
        and lab.call(NAME, "table", day) == table(rows, new, day - 1),
        "incorrect reused table",
    )


def accept_atomic(lab, walker, action, proof, expected):
    link = walker.build(src.SLOTS[0])
    data = compact.evidence(link)
    args = (data, expected, action.proposal, action.payload, proof)
    prior = lab.call(NAME, "supportedSlot")
    # The source has already issued the event, but E is still in the future
    # on the first call. Later refusals isolate the payload and observation.
    clock(lab, 5771)
    atomic.abort(lab, NAME, expected, action, args, "NotUsable()")
    clock(lab, 5799)
    atomic.abort(
        lab, NAME, expected, action, (*args[:3], b"\x02" * 32, proof), "WrongAction()"
    )
    wrong = ((*expected[0][:1], ZERO, *expected[0][2:]), *expected[1:])
    atomic.abort(
        lab, NAME, expected, action, (data, wrong, *args[2:]), "WrongCheckpoint()"
    )
    check(lab.call(NAME, "supportedSlot") == prior, "support advanced on refusal")
    answer, logs = lab.push(local.APP, "advanceAndConsume", *args, seat=2, preview=1)
    check(answer == action.event_id, "different action id")
    row = confirm_delivery(lab, walker, action, link, expected, logs)
    lab.push(local.APP, "advanceAndConsume", *args, seat=1, refused="BadSequence()")
    check(row["calldata"] == lab.receipts[-1]["calldata"], "different repeat")
    return expected


def confirm_delivery(lab, walker, action, link, expected, logs):
    atomic.published(lab, NAME, expected, action, logs)
    row = lab.receipts[-1]
    row["events"] = [
        {k: item[k] for k in ("address", "topics", "data")} for item in logs
    ]
    for event in logs:
        check(
            event["address"] in (lab.addresses[NAME], lab.addresses[local.APP])
            and event["transactionHash"] == row["tx"]
            and not event["removed"],
            "wrong log source",
        )
    (note,) = [x for x in logs if x["topics"][0] == compact.REMEMBERED]
    (votes,) = [x for x in logs if x["topics"][0] == compact.SUPPORT]
    check(
        note["topics"][1:] == [hx(expected[0][1]), hx(commitment(expected))]
        and raw(note["data"]) == encode([OBS], [expected]),
        "unexpected published observation",
    )
    hroot = compact.describe(link[-1][-1])[1]
    check(
        votes["topics"][1:]
        == [hx(u(expected[1] // 8, 32)), hx(expected[0][10]), hx(hroot)],
        "wrong endorsement",
    )
    stop, weight, w, x, f = decode(["uint64"] * 5, raw(votes["data"]))
    check(stop == expected[2] and 6 * weight > 2 * max(w - f, 2 * x), "support")
    walker.verify(link, expected, (weight, w, x, f))
    return row


def calldata_ids(lab, args):
    result = {}
    for method in ("inspect", "consume"):
        data = raw(calldata(lab.artifacts[local.APP], method, *args))
        result[method] = {"size": len(data), "keccak": hx(keccak(data))}
    return result


def finish(lab, source, selected, paths, action, accepted_slot, *, extra_delivery=None):
    """Both finalized roots survive. The same source event can take effect only once."""
    rows = []
    check(
        len(selected) == 2 and selected[0][0][1] != selected[1][0][1],
        "single checkpoint",
    )
    for slot, o in zip(src.SLOTS, selected, strict=True):
        check(
            o[0][4] == slot
            and lab.call(source, "observation", o[0][1]) == commitment(o),
            "unpublished",
        )
        args = (o, action.proposal, action.payload, proof_for(paths, slot, action))
        check(
            decode(["bytes32", "bool"], lab.call(local.APP, "inspect", *args))
            == (action.event_id, True),
            "unknown event",
        )
        ids = calldata_ids(lab, args)
        lab.push(local.APP, "consume", *args, seat=1, refused="AlreadyRecorded()")
        check(
            lab.receipts[-1]["calldata"] == ids["consume"]["keccak"],
            "different readout",
        )
        rows.append(
            {
                "slot": slot,
                "source": hx(o[0][1]),
                "stored": hx(commitment(o)),
                "abi": hx(encode([OBS], [o])),
                "deliveredHere": slot == accepted_slot,
                **ids,
            }
        )
    records = [
        x
        for x in lab.receipts
        if x["accepted"]
        and x["action"]
        in (local.APP + ".consume", local.APP + ".advanceAndConsume", extra_delivery)
    ]
    check(
        len(records) == 1 and records[0]["seat"] == 2 and records[0]["preview"] == 1,
        "unexpected deliveries",
    )
    check(
        lab.call(local.APP, "records", action.event_id) == action.payload
        and lab.rpc("eth_getBalance", lab.addresses[local.APP], "latest") == "0x0",
        "changed value or balance",
    )
    local.advance_time(lab.rpc, (action.end - 1) // 1000)
    check(
        decode(["bytes32", "bool"], lab.call(local.APP, "inspect", *args))
        == (action.event_id, True),
        "early expiry",
    )
    head = lab.rpc("eth_getBlockByNumber", "latest", False)
    destination = {
        "chainId": 31337,
        "header": {k: head[k] for k in ("number", "hash", "timestamp", "stateRoot")},
        "addresses": lab.addresses,
    }
    local.advance_time(lab.rpc, (action.end + 999) // 1000)
    lab.push(local.APP, "consume", *args, seat=1, refused="NotUsable()")
    check(
        lab.call(local.APP, "records", action.event_id) == action.payload, "lost record"
    )
    return {
        "observations": rows,
        "destination": destination,
        "delivered": records[0]["tx"],
        **report(lab),
    }


def compact_session(loaded, action, options, expected=None):
    _, pin, initial, _, frames, paths = loaded
    reuse = expected is not None
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, options.archive)
        deploy(lab, pin, initial)
        install(lab, NAME, 24, options.artifacts, options.readers)
        walk = Walk(lab, loaded)
        start = len(lab.receipts)
        for i, slot in enumerate(range(264, 5760, 288)):
            check(lab.call(NAME, "authorized", 20747 + i) == ZERO, "premature change")
            clock(lab, slot + 23)
            prev = walk.advance(slot, 1 + i % 2)
        prior = totals(lab.receipts[start:])
        plan_for(lab, loaded, prev, reuse)
        first, last = src.SLOTS
        proof = proof_for(paths, first, action)
        if reuse:
            earlier = accept_atomic(lab, walk, action, proof, expected)
        else:
            clock(lab, first + 23)
            earlier = walk.advance(first, 1)
            local.consume(lab, earlier, action, proof, seat=2)
        costs = totals(
            [
                x
                for x in lab.receipts[start + 20 :]
                if x["accepted"] and x["action"] != PLAN + ".open"
            ]
        )
        txs = result.read_results(lab, frames, first)
        clock(lab, last + 23)
        second = walk.advance(last, 2)
        archived = result.read_results(lab, frames, first, observation=earlier)
        later = result.read_results(lab, frames, last, observation=second)
        result.cross_check(lab, frames, earlier, second, txs, archived, later)
        check(
            [r["tally"] for r in walk.published[-3:]]
            == [
                (114880, 138456, 138456, 0),
                (118040, 138648, 138648, 0),
                (115040, 138648, 138648, 0),
            ],
            "support weights",
        )
        return dict(
            prefix=prior,
            fromOldCheckpointToAction=costs,
            history=walk.published,
            transactions=txs,
            archivedTransactions=archived,
            laterTransactions=later,
            **finish(lab, NAME, (earlier, second), paths, action, first),
        )


def full_session(loaded, action, options):
    frames, paths = loaded[4:]
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, options.archive)
        log = signed.install(lab, loaded)
        observed = log["observations"]
        previous = observed[src.FIX // 8]
        selected = [observed[slot // 8] for slot in src.SLOTS]
        latest = observed[max(observed)][0]
        n = latest[5]
        check(
            decode(
                ["bytes32", "uint64", "uint64", "uint64", "uint32", "uint64"],
                lab.call(full.NAME, "latest"),
            )
            == (latest[1], latest[3], latest[4], n, latest[7], latest[6]),
            "full archive tip",
        )
        replay = totals(lab.receipts)
        clock(lab, 5840)
        install(lab, full.NAME, 20, options.artifacts, options.readers)
        plan_for(lab, loaded, previous, False)
        local.consume(
            lab, selected[1], action, proof_for(paths, src.SLOTS[1], action), seat=2
        )
        txs = result.read_results(lab, frames, src.SLOTS[0], observation=selected[0])
        second = result.read_results(lab, frames, src.SLOTS[1], observation=selected[1])
        result.cross_check(lab, frames, *selected, txs, second)
        return dict(
            history={
                "charges": replay,
                "blocks": len(frames),
                "finalized": len(observed),
                "latest": n,
                "verified": log["verifiedRealizations"],
                "transitions": len(log["authorizations"]),
            },
            transactions=txs,
            laterTransactions=second,
            **finish(lab, full.NAME, selected, paths, action, src.SLOTS[1]),
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--readers", type=Path, required=True)
    p.add_argument("--artifacts", type=Path, required=True)
    p.add_argument("--full", action="store_true")
    p.add_argument("--output", type=Path, required=True)
    options = p.parse_args()
    check(not options.output.exists(), "output exists")
    loaded, action = src.load(options.source)
    print("checked input", src.CLOSED, flush=True)
    if options.full:
        sessions = {"full": full_session(loaded, action, options)}
    else:
        direct = compact_session(loaded, action, options)
        print("direct", direct["fromOldCheckpointToAction"], flush=True)
        expected = decode([OBS], raw(direct["observations"][0]["abi"]))[0]
        bundle = compact_session(loaded, action, options, expected)
        print("bundle", bundle["fromOldCheckpointToAction"], flush=True)
        for field in (
            "observations",
            "transactions",
            "runtime",
            "prefix",
            "archivedTransactions",
            "laterTransactions",
        ):
            check(direct[field] == bundle[field], "inconsistent " + field)
        sessions = {"direct": direct, "bundle": bundle}
    with options.output.open("x", encoding="utf-8") as f:
        json.dump(
            {
                "scope": "private synthetic local EVM, no external submission",
                "sourceProfile": src.PROFILE,
                "sourceSeal": src.CLOSED,
                "pin": hx(src.PIN),
                "event": hx(action.event_id),
                "sessions": sessions,
            },
            f,
            indent=2,
        )
        f.write("\n")
    print("passed", list(sessions))


if __name__ == "__main__":
    main()
