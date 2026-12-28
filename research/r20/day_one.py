"""Exercise 0c29 on both signed readers, always on a fresh loopback chain."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import blob, check, parse, u
from research.r20_compact import replay as short
from research.r20_compact.source import make_link
from research.r20_native import replay as full
from research.r20_native.day1 import load
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab

from .day_one_check import PLAN_KEY, ROSTER_KEY, audit
from .local import PLAN, open_plan, origin
from .model import START, STEP, ZERO, commitment
from .projection import FIX_MS, fault, flip
from .scale import OPENED

SOURCE = "DayOneHandover"
WEIGHTS = "R20FirstWeights"
DAY = 20747


def inspect_table(lab, r, prior, observation, openings, artifacts):
    base = lab.out
    lab.out = artifacts
    key = observation[0]
    source = {20: full.NAME, 21: short.NAME, 22: "R20Late"}[key[-1]]
    p = origin(
        lab,
        source,
        lab.call(source, "bootstrap"),
        key[0],
        key[8],
        verifier_version=key[-1],
    )
    check(
        lab.call(source, "observation", key[1]) == commitment(observation),
        "unaccepted observation",
    )
    # The ordinary Rule 20 reader must refuse this same signed synthetic input.
    lab.push(PLAN, "constructor", p, START, STEP, FIX_MS)
    lab.push(SOURCE, "constructor", p)
    addr = lab.addresses[SOURCE]
    code = keccak(raw(lab.rpc("eth_getCode", addr, "latest")))
    lab.push(WEIGHTS, "constructor", addr, p[2], code, addr, code, DAY - 1)
    proof, opens = openings[264][PLAN_KEY], openings[264][ROSTER_KEY]
    args = (observation, DAY, proof, opens)
    lab.push(PLAN, "open", *args, seat=1, refused="WrongCheckpoint()")
    lab.push(
        SOURCE,
        "open",
        *args[:-1],
        openings[265][ROSTER_KEY],
        seat=2,
        refused="WrongBlock()",
    )
    lab.push(
        SOURCE,
        "open",
        observation,
        DAY,
        openings[263][PLAN_KEY],
        opens,
        seat=1,
        refused="WrongBlock()",
    )
    lab.push(
        SOURCE,
        "open",
        observation,
        DAY,
        proof,
        opens[:-1],
        seat=1,
        refused="InvalidProof()",
    )
    wrong = (key, observation[1], 288, observation[3])
    lab.push(SOURCE, "open", wrong, DAY, proof, opens, seat=1, refused="BadAuthority()")
    wrong = (key, observation[1], observation[2], r.root)
    lab.push(SOURCE, "open", wrong, DAY, proof, opens, seat=1, refused="BadAuthority()")
    fake = (*key[:11], key[11] + 1)
    lab.push(
        SOURCE,
        "open",
        (fake, *observation[1:]),
        DAY,
        proof,
        opens,
        seat=1,
        refused="Unavailable()",
    )
    fault(lab, "UnavailableTable()", SOURCE, "table", DAY)
    lab.push(WEIGHTS, "open", DAY, r.weights, seat=1, refused="UnavailableTable()")
    expected = r.keys_hash, r.weights_hash, r.count, r.w, r.x, r.f
    open_plan(lab, *args, expected, seat=2, contract=SOURCE)
    lab.push(SOURCE, "open", *args, seat=1, refused="AlreadyOpened()")
    lab.push(WEIGHTS, "open", DAY, r.weights, seat=2, refused="UnavailableTable()")
    changed = list(prior)
    changed[0] = (*prior[0][:6], prior[0][6] + 1)
    lab.push(SOURCE, "bind", changed, seat=1, refused="WrongRoster()")
    fault(lab, "UnavailableTable()", SOURCE, "keys", DAY - 1)
    _, (event,) = lab.push(SOURCE, "bind", prior, seat=2, preview=1)
    check(
        event["topics"]
        == [
            hx(keccak(b"KeysBound(bytes32,bytes32,uint32)")),
            hx(key[9]),
            hx(r.keys_hash),
        ]
        and raw(event["data"]) == u(r.count, 32)
        and lab.call(SOURCE, "keys", DAY - 1)
        == encode(["bytes32", "uint32"], [r.keys_hash, r.count]),
        "key order",
    )
    lab.push(
        WEIGHTS, "open", DAY, flip(r.weights, 7), seat=1, refused="BadWeightTable()"
    )
    fault(lab, "Unavailable()", WEIGHTS, "packed", DAY)
    _, (event,) = lab.push(WEIGHTS, "open", DAY, r.weights, seat=2, preview=1)
    check(
        event["topics"] == [OPENED, hx(u(DAY, 32)), hx(r.keys_hash), hx(r.weights_hash)]
        and decode(["bytes"], lab.call(WEIGHTS, "packed", DAY)) == (r.weights,)
        and decode(
            ["uint32", "uint64", "uint64", "uint64"], lab.call(WEIGHTS, "totals", DAY)
        )
        == (r.count, r.w, r.x, r.f),
        "wrong table",
    )
    lab.push(WEIGHTS, "open", DAY, r.weights, seat=1, refused="AlreadyOpen()")
    lab.out = base


def totals(rows):
    return {
        "count": len(rows),
        "gas": sum(x["gas"] for x in rows),
        "bytes": sum(x["size"] for x in rows),
    }


def report(lab):
    fees = {}
    for row in lab.receipts:
        name = row["action"] if row["accepted"] else "refusals"
        fees.setdefault(name, []).append(row)
    return {
        "charges": {name: totals(rows) for name, rows in fees.items()},
        "receipts": lab.receipts,
        "runtime": {
            n: hx(keccak(raw(lab.rpc("eth_getCode", a, "latest"))))
            for n, a in lab.addresses.items()
        },
    }


def run(folder, artifacts, full_out, short_out):
    loaded = load(folder)
    summary, r = audit(folder, loaded)
    clock, pin, initial, lists, frames, openings = loaded
    rows = parse((folder / "history/finalizations.json").read_bytes())

    def link(old, end):
        return make_link(clock, lists, frames, openings, old, end)

    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, full_out)
        result = full.install(
            lab,
            clock,
            pin,
            initial,
            lists,
            frames,
            stops={263, 264, 279, 280, 287, 288, 319, 327},
        )
        obs = result["observations"]
        check(
            len(obs) == len(rows) == 37
            and result["authorizations"][DAY]
            == (obs[33][0][1], obs[33][0][10], 280, 280),
            "old finality",
        )
        for row in rows:
            o = obs[row["epoch"]]
            check(
                o[0][1] == blob(row["root"]) and o[1] == o[2] == row["at"],
                "ordinary FFG",
            )
            if row["at"] in openings:
                check(
                    decode(
                        ["bool"],
                        lab.call(
                            full.NAME,
                            "verifyRealization",
                            o,
                            openings[row["at"]]["0x0c1a"],
                        ),
                    )
                    == (True,),
                    "different realized state",
                )
        seen = [
            i
            for i, x in enumerate(lists[DAY])
            if decode(["bool"], lab.call(full.NAME, "seen", 40, x[3]))[0]
        ]
        check(seen == [1, 2, 3, 4, 5], "missing voter")
        inspect_table(lab, r, lists[DAY - 1], obs[33], openings, artifacts)
        ordinary = report(lab)
        print(
            "Full",
            len(obs),
            "records, 40th epoch seats",
            seen,
            ordinary["charges"][SOURCE + ".open"],
            flush=True,
        )
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, short_out)
        short.deploy(lab, pin, initial)
        first = link(0, 264)
        before = lab.call(short.NAME, "latest")
        # Just 71,000 at 286 is equality. A caller cannot use that prefix.
        lab.push(
            short.NAME,
            "advance",
            short.evidence((*first[:-1], first[-1][:-1])),
            seat=1,
            refused="BadLink()",
        )
        check(lab.call(short.NAME, "latest") == before, "premature advance")
        start, weight = short.submit(lab, first, seat=2)
        check(
            weight == (90000, r.w, r.x, r.f) and start[2] == 287, "pre-switch support"
        )
        inspect_table(lab, r, lists[DAY - 1], start, openings, artifacts)
        before = lab.call(short.NAME, "latest")
        lab.push(
            short.NAME,
            "advance",
            short.evidence(link(264, 304)),
            seat=1,
            refused="BadLink()",
        )
        check(
            lab.call(short.NAME, "latest") == before
            and lab.call(short.NAME, "observation", obs[38][0][1]) == ZERO,
            "underweight endorsement",
        )
        end, other = short.submit(lab, link(264, 296), seat=1)
        check(other == (88000, r.w, r.x, r.f) and end[2] == 319, "wrong day two")
        for point in start, end:
            peer = obs[point[0][3]]
            check(
                point[0][:-1] == peer[0][:-1]
                and point[0][-1] == 21
                and peer[0][-1] == 20
                and point[1] == peer[1]
                and point[2] == peer[2] + 7
                and point[3] == peer[3],
                "different signed conclusion",
            )
        check(
            lab.call(short.NAME, "observation", start[0][1]) == commitment(start),
            "history lost",
        )
        compact = report(lab)
        print(
            "Compact",
            compact["charges"][short.NAME + ".advance"],
            compact["charges"][SOURCE + ".open"],
            flush=True,
        )
    return {
        "scope": "synthetic 0c29 under native rules 1,2, no outbound action",
        "inputs": summary,
        "full": ordinary,
        "compact": compact,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "contracts", "full", "short", "file"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    result = run(args.folder, args.contracts, args.full, args.short)
    with args.file.open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2, sort_keys=True)
        out.write("\n")
    print(sha256(args.file.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
