"""Price two authenticated record openings and weight reuse on fixed example roots."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, u
from research.r20_list import example, parse_list, projection
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab

from .local import PLAN, open_plan, remember
from .model import DAY_MS, START, snapshot
from .projection import desired, fault, flip, install

GENESIS = START - DAY_MS
WEIGHTS = "R20Weights"
OPENED = hx(keccak(b"TableOpened(uint32,bytes32,bytes32,uint32)"))


def point(t, count):
    key = b"\x0c\x17" + t.key[2:]
    # Extra unrelated registration leaves are only for proof-length sensitivity.
    # No assertion that these leaves are native registration records.
    fillers = {b"\x0c\x01" + u(i, 4): b"\x0c\x01" + keccak(u(i)) for i in range(count)}
    data = {t.key: t.value, key: t.current.ce, **fillers}
    s = t.activation_slot
    snap = snapshot(t, s - 24, data, at=s - 8, through=s - 1, genesis=GENESIS)
    return snap, (
        snap.observed,
        t.current.day,
        snap.prove(t.key),
        snap.prove(key),
        desired(t),
    )


def prepare(t, fill):
    # Start an illustrative day earlier to compare two independent plans.
    # The new clock, heights and roots belong only to this projection.
    prior = t.previous
    origin = parse_list(prior.day - 1, prior.entries)
    pre = replace(t, previous=origin, current=prior)
    selected = replace(t, activation_slot=576)
    a, inputs = point(pre, 0)
    b, other = point(selected, fill)
    return selected, (a, b), (inputs, other)


def weight_trial(lab, t, samples, args, pin):
    addr = lab.addresses[PLAN]
    code = keccak(raw(lab.rpc("eth_getCode", addr, "latest")))
    lab.push(WEIGHTS, "constructor", addr, pin, code)
    day = t.current.day
    check(lab.call(PLAN, "bootstrap") == pin, "provider pin")
    for s in samples:
        remember(lab, s)
    # Historical opening still works after a second checkpoint arrived.
    open_plan(lab, *args[1], seat=1)
    cost = lab.receipts[-1]
    w = t.current.weights
    lab.push(WEIGHTS, "open", day, w, seat=2, refused="UnavailableTable()")
    open_plan(lab, *args[0], seat=2)
    fault(lab, "Unavailable()", WEIGHTS, "totals", day)
    lab.push(
        WEIGHTS, "open", day, flip(w, len(w) - 2), seat=2, refused="BadWeightTable()"
    )
    if (t.previous.count, t.previous.keys) != (t.current.count, t.current.keys):
        lab.push(WEIGHTS, "open", day, w, seat=2, refused="DifferentKeys()")
        fault(lab, "Unavailable()", WEIGHTS, "totals", day)
        return cost, None
    answer, (event,) = lab.push(WEIGHTS, "open", day, w, seat=1, preview=2)
    charge = lab.receipts[-1]
    c = t.current
    check(
        not answer
        and event["address"] == lab.addresses[WEIGHTS]
        and event["topics"]
        == [OPENED, hx(u(day, 32)), hx(c.keys_hash), hx(c.weights_hash)]
        and raw(event["data"]) == u(c.count, 32),
        "table event",
    )
    check(
        lab.call(WEIGHTS, "totals", day)
        == encode(["uint32", "uint64", "uint64", "uint64"], [c.count, c.w, c.x, c.f]),
        "tallies",
    )
    check(decode(["bytes"], lab.call(WEIGHTS, "packed", day)) == (w,), "weights")
    lab.push(WEIGHTS, "open", day, w, seat=2, refused="AlreadyOpen()")
    return cost, charge


def run(out, t, fill=0):
    transition, samples, args = prepare(t, fill)
    with chain(timestamp=GENESIS // 1000) as rpc:
        lab = Lab(rpc, out)
        pin = install(lab, transition, samples, genesis=GENESIS)
        cost, charge = weight_trial(lab, transition, samples, args, pin)
        return {
            "basis": "two fixed checkpoints without vote verification",
            "bootstrap": hx(pin),
            "entries": t.current.count,
            "extraLeaves": fill,
            "planBytes": list(map(len, args[1][2:4])),
            "proofGas": cost["gas"],
            "proofBytes": cost["size"],
            "weightsGas": charge["gas"] if charge else None,
            "weightsBytes": charge["size"] if charge else None,
            "recurringGas": cost["gas"] + charge["gas"] if charge else None,
            "receipts": lab.receipts,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("result", type=Path)
    parser.add_argument("--archives", nargs=3, type=Path)
    cli = parser.parse_args()
    cases = [run(cli.out, example())]
    if cli.archives:
        for size, folder in zip((1000, 2000, 4096), cli.archives, strict=True):
            t = projection(folder, size)
            for extra in (0, size):
                row = run(cli.out, t, extra)
                print(
                    size,
                    extra,
                    row["proofGas"],
                    row["weightsGas"],
                    row["recurringGas"],
                    flush=True,
                )
                cases.append(row)
    with cli.result.open("x", encoding="utf-8") as f:
        json.dump(cases, f, indent=2, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    main()
