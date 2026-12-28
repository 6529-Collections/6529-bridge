"""Local atomic update and SetRecord. The FixedHistory input supplies no votes."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from eth_abi import encode

from reader.codec import check
from research.r20_list import example
from tools.r19.daily_cost import chain, hx
from tools.r19.shs_cost import STATE, Lab

from .local import APP, BOOK, EVENT, PLAN, advance_time, open_plan, remember
from .model import OBS, START, STEP, ZERO, action, commitment, snapshot
from .projection import desired, flip, historical, install, request


def published(lab, source, o, record, logs):
    selected, root = o[0], o[0][1]
    check(
        lab.call(source, "observation", root) == commitment(o)
        and lab.call(source, "latest") == encode([STATE], [selected]),
        "new state",
    )
    check(lab.call(APP, "records", record.event_id) == record.payload, "effect")
    events = [item for item in logs if item["address"] == lab.addresses[APP]]
    check(
        len(events) == 1
        and not events[0]["removed"]
        and events[0]["topics"]
        == [EVENT, hx(record.event_id), hx(record.proposal), hx(root)]
        and events[0]["data"] == hx(record.payload),
        "unexpected action",
    )


def earlier(lab, source, o, row):
    check(lab.call(source, "observation", o[0][1]) == ZERO, "already reached")
    return lab.call(source, "latest"), lab.call(APP, "records", row.event_id)


def abort(lab, source, o, row, data, code):
    before = earlier(lab, source, o, row)
    lab.push(APP, "advanceAndConsume", *data, seat=1, refused=code)
    check(earlier(lab, source, o, row) == before, "failed operation changed state")


def run(artifacts):
    t = example()
    first, second = (replace(action(t, i), end=START + 340 * STEP) for i in (10, 11))
    data = {x.key: x.value for x in (first, second)}
    a, b = snapshot(t, 296, data), snapshot(t, 304, data)
    # This test fixture stipulates support through slot 287.
    # A paired CAP_INACTIVE flag only works with the matching roster record.
    key = b"\x0c\x17" + t.key[2:]
    records = {key: t.current.ce[:-1] + b"\1", t.key: flip(t.value, 146)}
    capped = snapshot(t, 264, records, through=287)

    def held(bits, slot):
        wrong = {
            key: records[key][:-1] + bytes([bits]),
            t.key: t.value[:146] + bytes([bits]) + t.value[147:],
        }
        return snapshot(t, slot, wrong, at=284, through=287)

    others = [held(2, 265), held(3, 266), held(4, 267)]
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, artifacts)
        pin = install(lab, t, [capped, *others, a, b])
        advance_time(rpc, first.end // 1000 - 120)
        for sample in [capped, *others]:
            remember(lab, sample)
        for sample in others:
            lab.push(
                PLAN,
                "open",
                sample.observed,
                t.current.day,
                sample.prove(t.key),
                sample.prove(key),
                seat=1,
                refused="WrongPlan()",
            )
        open_plan(
            lab,
            capped.observed,
            t.current.day,
            capped.prove(t.key),
            capped.prove(key),
            desired(t),
            seat=2,
        )
        old = encode([OBS], [a.observed])
        new = encode([OBS], [b.observed])
        args = (old, *request(a, first))
        abort(
            lab, BOOK, a.observed, first, (old, *request(b, first)), "WrongCheckpoint()"
        )
        abort(
            lab, BOOK, a.observed, first, (*args[:-1], args[-1][:-1]), "InvalidProof()"
        )
        abort(
            lab,
            BOOK,
            a.observed,
            first,
            (*args[:3], second.payload, args[4]),
            "WrongAction()",
        )
        check(int.from_bytes(lab.call(BOOK, "cursor"), "big") == 4, "rollback")
        answer, logs = lab.push(APP, "advanceAndConsume", *args, seat=2, preview=1)
        check(answer == first.event_id, "receipt")
        published(lab, BOOK, a.observed, first, logs)
        historical(lab, a, second.key, second.value)
        abort(
            lab, BOOK, b.observed, first, (new, *request(b, first)), "AlreadyRecorded()"
        )
        # A failed bundled call does not prevent direct publication.
        lab.push(BOOK, "advance", new, seat=1, preview=2)
        lab.push(
            APP, "consume", *request(b, first), seat=2, refused="AlreadyRecorded()"
        )
        answer, logs = lab.push(APP, "consume", *request(b, second), seat=1, preview=2)
        check(answer == second.event_id, "second receipt")
        published(lab, BOOK, b.observed, second, logs)
        historical(lab, a, first.key, first.value)
        historical(lab, b, first.key, first.value)
        return {
            "bootstrap": hx(pin),
            "authority": "fixed-examples-only",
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
        if r["accepted"] and r["action"] in (
            "Handover.open",
            "RecordReceiver.advanceAndConsume",
            "RecordReceiver.consume",
        ):
            print(r["action"], r["gas"], "gas", r["size"], "bytes")


if __name__ == "__main__":
    main()
