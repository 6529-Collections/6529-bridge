"""Exercise record and timing semantics under a fixed test archive, without votes."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_list import example
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import Lab

from .local import (
    APP,
    BOOK,
    PLAN,
    READER,
    advance_time,
    consume,
    deploy_receiver,
    open_plan,
    origin,
    remember,
)
from .model import START, STEP, ZERO, action, commitment, snapshot

FIX_MS = 79_200_000
FIRST = 20747


def flip(b, offset):
    return b[:offset] + bytes([b[offset] ^ 1]) + b[offset + 1 :]


def install(lab, t, samples, *, genesis=START):
    digests = [commitment(s.observed) for s in samples]
    pin = keccak(
        encode(
            ["bytes32", "bytes32", "bytes32[]"],
            [keccak(b"6529.FixedHistory.Test.v1"), t.schedule_root, digests],
        )
    )
    lab.push(BOOK, "constructor", t.schedule_root, digests)
    trusted = origin(lab, BOOK, pin, t.network, t.schedule_root)
    deploy_receiver(lab, trusted, lab.out)
    lab.push(READER, "constructor", trusted)
    lab.push(PLAN, "constructor", trusted, genesis, STEP, FIX_MS)
    check(
        int.from_bytes(lab.call(PLAN, "firstSlot", FIRST), "big") == t.activation_slot,
        "midnight slot",
    )
    return pin


def desired(t):
    c = t.current
    return c.keys_hash, c.weights_hash, c.count, c.w, c.x, c.f


def fault(lab, error, name, method, *args):
    data = calldata(lab.artifacts[name], method, *args)
    lab.rpc(
        "eth_call",
        {"to": lab.addresses[name], "data": data},
        "latest",
        expected_error=hx(keccak(error.encode())[:4]),
    )


def historical(lab, sample, key, expected):
    result = lab.call(READER, "value", sample.observed, key, sample.prove(key))
    check(
        decode(["bool", "bytes"], result) == (expected is not None, expected or b""),
        "read",
    )


def bad_plans(t, k17, good):
    yield "before fix", snapshot(t, 263, good), "BadClock()"
    for i, offset in enumerate([3, 4, 43, 47, 48, 80, 112, 117]):
        yield (
            f"plan byte {offset}",
            snapshot(
                t, 264 + i, {**good, t.key: flip(t.value, offset)}, at=280, through=287
            ),
            "WrongPlan()",
        )
    yield (
        "detached flag",
        snapshot(t, 272, {**good, t.key: flip(t.value, 146)}, at=280, through=287),
        "WrongRoster()",
    )
    yield (
        "list mismatch",
        snapshot(t, 273, {**good, k17: flip(good[k17], 83)}, at=281, through=287),
        "WrongRoster()",
    )
    yield (
        "new votes",
        snapshot(t, 274, good, at=282, through=287, voting=t.current.root),
        "BadAuthority()",
    )
    yield "boundary", snapshot(t, 275, good, at=283, through=288), "BadAuthority()"
    yield "late", snapshot(t, 276, good, at=289, through=293), "BadAuthority()"
    yield (
        "wrong rule",
        snapshot(t, 277, good, at=284, through=287, rule=19),
        "WrongCheckpoint()",
    )
    yield (
        "unrecognized prefix",
        snapshot(t, 278, good, at=285, through=287, schedule=keccak(b"other")),
        "WrongCheckpoint()",
    )


def handover(lab, t, k17, refusals, ok):
    def args(s):
        return s.observed, FIRST, s.prove(t.key), s.prove(k17)

    for issue, s, error in refusals:
        remember(lab, s)
        lab.push(PLAN, "open", *args(s), seat=2, refused=error)
        lab.receipts[-1]["case"] = issue
        fault(lab, "UnavailableTable()", PLAN, "table", FIRST)
    lab.push(PLAN, "open", *args(ok), seat=1, refused="Unavailable()")
    remember(lab, ok, seat=2)
    historical(lab, ok, t.key, t.value)
    historical(lab, ok, k17, t.current.ce)
    historical(lab, ok, bytes.fromhex("0c290000510c"), None)
    lab.push(
        PLAN,
        "open",
        *args(ok)[:-1],
        ok.prove(k17)[:-1],
        seat=1,
        refused="InvalidProof()",
    )
    open_plan(lab, *args(ok), desired(t), seat=2)
    lab.push(PLAN, "open", *args(ok), seat=1, refused="AlreadyOpened()")


def bad_authorizations(t):
    # Every case has its own real path under the same application root.
    # Use independent proposal IDs so absence of an effect is testable.
    for i, offset in enumerate([3, 4, 36, 68, 100, 132, 171, 172, 192, 224, 264, 272]):
        a = action(t, 20 + i)
        yield f"authorization byte {offset}", a, flip(a.value, offset), "WrongAction()"
    a = action(t, 42)
    yield "zero issue time", a, a.value[:256] + bytes(8) + a.value[264:], "NotUsable()"
    a = replace(action(t, 43), issued=START + 301 * STEP)
    yield "issued after source", a, a.value, "NotUsable()"
    a = action(t, 44)
    yield "extra bytes", a, a.value + b"\0", "WrongAction()"


def request(s, a):
    return s.observed, a.proposal, a.payload, s.prove(a.key)


def reject(lab, s, a, error, case):
    lab.push(APP, "consume", *request(s, a), seat=1, refused=error)
    lab.receipts[-1]["case"] = case
    check(lab.call(APP, "records", a.event_id) == ZERO, "unexpected effect")


def deliveries(lab, first, later, pair, broken):
    a, b = pair
    remember(lab, first)
    # Time is still before issuance and before the source state.
    reject(lab, first, a, "NotUsable()", "too early")
    remember(lab, later, seat=2)
    historical(lab, first, a.key, a.value)
    historical(lab, later, a.key, a.value)
    historical(lab, later, b.key, b.value)
    historical(lab, later, a.key[:2] + ZERO, None)
    args = request(first, a)
    advance_time(lab.rpc, a.start // 1000 - 1)
    fault(lab, "NotUsable()", APP, "consume", *args)
    advance_time(lab.rpc, a.start // 1000)
    check(
        a.read(
            a.key,
            a.value,
            source_ms=first.observed[0][6],
            destination_seconds=a.start // 1000,
        )
        == a.event_id,
        "time reference",
    )
    check(
        decode(["bytes32", "bool"], lab.call(APP, "inspect", *args))
        == (a.event_id, False),
        "inclusive",
    )
    # The other event opens a millisecond later.
    fault(lab, "NotUsable()", APP, "consume", *request(later, b))
    advance_time(lab.rpc, a.start // 1000 + 1)
    check(
        decode(["bytes32", "bool"], lab.call(APP, "inspect", *request(later, b)))
        == (b.event_id, False),
        "first usable second after millisecond",
    )
    for issue, row, _, error in broken:
        reject(lab, first, row, error, issue)
    for event, reason, case in [
        (replace(a, payload=ZERO), "WrongAction()", "zero payload"),
        (replace(a, payload=flip(a.payload, 0)), "WrongAction()", "other payload"),
        (replace(a, proposal=ZERO), "WrongAction()", "zero proposal"),
        (replace(a, proposal=flip(a.proposal, 0)), "WrongAction()", "absent"),
    ]:
        reject(lab, first, event, reason, case)
    obs, proposal, payload, proof = args
    for v, err, case in [
        ((obs, proposal, payload, proof[:-1]), "InvalidProof()", "short proof"),
        ((obs, proposal, payload, flip(proof, -2)), "InvalidProof()", "wrong sibling"),
        ((later.observed, proposal, payload, proof), "WrongBlock()", "different root"),
        (
            ((obs[0], obs[1], obs[2] + 1, obs[3]), proposal, payload, proof),
            "Unavailable()",
            "altered observation",
        ),
        ((obs, b.proposal, b.payload, proof), "WrongKey()", "another ID"),
    ]:
        lab.push(APP, "consume", *v, seat=1, refused=err)
        lab.receipts[-1]["case"] = case
    # A failed caller has no privilege at retry. Two roots carry the same event.
    consume(lab, obs, a, proof, seat=2)
    lab.push(APP, "consume", *args, seat=1, refused="AlreadyRecorded()")
    lab.push(APP, "consume", *request(later, a), seat=1, refused="AlreadyRecorded()")
    consume(lab, later.observed, b, later.prove(b.key), seat=1)
    check(lab.call(APP, "records", a.event_id) == a.payload, "first effect changed")
    advance_time(lab.rpc, a.end // 1000)
    fault(lab, "NotUsable()", APP, "inspect", *args)
    check(
        decode(["bytes32", "bool"], lab.call(APP, "inspect", *request(later, b)))
        == (b.event_id, True),
        "last millisecond",
    )
    advance_time(lab.rpc, a.end // 1000 + 2)
    lab.push(APP, "consume", *request(later, b), seat=2, refused="NotUsable()")
    historical(lab, first, a.key, a.value)
    for row in pair:
        check(
            lab.call(APP, "records", row.event_id) == row.payload,
            "expired effect changed",
        )


def run(out):
    t = example()
    k17 = b"\x0c\x17" + t.key[2:]
    plan = {t.key: t.value, k17: t.current.ce}
    negatives = list(bad_plans(t, k17, plan))
    ready = snapshot(t, 279, plan, at=286, through=287)
    pair = (action(t, 1), action(t, 2, 1))
    broken = list(bad_authorizations(t))
    app = {a.key: a.value for a in pair}
    first = snapshot(t, 296, {**app, **{a.key: v for _, a, v, _ in broken}})
    later = snapshot(t, 304, app)
    snapshots = [s for _, s, _ in negatives] + [ready, first, later]
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, out)
        pin = install(lab, t, snapshots)
        handover(lab, t, k17, negatives, ready)
        deliveries(lab, first, later, pair, broken)
        check(
            int.from_bytes(lab.call(BOOK, "cursor"), "big") == len(snapshots),
            "missing sample",
        )
        return {
            "authority": "fixed-examples-only",
            "bootstrap": hx(pin),
            "records": [hx(r.event_id) for r in pair],
            "receipts": lab.receipts,
        }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    cli.add_argument("result", type=Path)
    args = cli.parse_args()
    report = run(args.out)
    rows = report["receipts"]
    with args.result.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, sort_keys=True)
        f.write("\n")
    print(len(rows), "transactions", sum(not r["accepted"] for r in rows), "refusals")
    for r in rows:
        if r["accepted"] and r["action"] in ("Handover.open", "RecordReceiver.consume"):
            print(r["action"], r["gas"], "gas", r["size"], "bytes")


if __name__ == "__main__":
    main()
