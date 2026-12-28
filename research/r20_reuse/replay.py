"""Use already validated pairs across the day only with an authenticated v2 plan."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, u
from research.r20.day_one import report, totals
from research.r20.day_one_check import PLAN_KEY, ROSTER_KEY, audit
from research.r20.model import OBS, START, ZERO, commitment
from research.r20.projection import flip
from research.r20_compact import replay
from research.r20_compact.source import make_link
from research.r20_native.day1 import load
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab

NAME = "R20Pair"
DAY = 20747
REUSED = hx(keccak(b"Reused(uint32,bytes32,bytes32,uint32)"))


def pairs(entries):
    return keccak(b"".join(row[4] + row[0] for row in entries))


def table(entries, root, origin):
    total = sum(e[6] for e in entries)
    x = sum(e[6] for e in entries if e[1])
    f = sum(e[6] for e in entries if e[2])
    return encode(
        ["bytes32", "bytes32", "uint32", "uint64", "uint64", "uint64"],
        [root, pairs(entries), origin, total, x, f],
    )


def observed(lab, sample):
    stored = lab.call(NAME, "observation", sample[0][1])
    check(stored == commitment(sample), "different archive event")
    return {
        "abi": hx(encode([OBS], [sample])),
        "stored": hx(stored),
        "source": hx(sample[0][1]),
        "slot": sample[0][4],
        "realizedAt": sample[1],
        "supportedThrough": sample[2],
    }


def deploy(lab, pin, initial):
    check(replay.start_pin(initial) == pin, "bootstrap")
    helpers = ["R20Body", "R20Proofs", "PairPermit"]
    for helper in helpers:
        lab.push(helper, "constructor")
    lab.push(NAME, "constructor", pin, initial, *(lab.addresses[k] for k in helpers))
    check(lab.call(NAME, "bootstrap") == pin, "anchor mismatch")


def checked_reuse(lab, args, decision, after, rows, initial, proofs):
    old_root = initial[-1][11]
    root = lab.call(NAME, "authorized", DAY)
    before = lab.call(NAME, "latest")
    blank = ZERO * 6

    def fixed(wanted):
        check(
            lab.call(NAME, "latest") == before
            and lab.call(NAME, "authorized", DAY) == root
            and lab.call(NAME, "table", DAY) == wanted
            and lab.call(NAME, "table", DAY - 1) == table(rows[DAY - 1], old_root, 0),
            "unexpected change",
        )

    fixed(blank)
    for reason, data in [
        ("WrongBlock()", (proofs[263][PLAN_KEY], *args[1:])),
        ("WrongBlock()", (args[0], proofs[265][ROSTER_KEY], args[2])),
        ("WrongKey()", (args[1], args[0], args[2])),
        ("InvalidProof()", (args[0], args[1][:-1], args[2])),
    ]:
        lab.push(NAME, "reuse", *data, seat=1, refused=reason)
        fixed(blank)
    if decision == "old":
        lab.push(NAME, "reuse", *args, seat=2, refused="InvalidPlan()")
        fixed(blank)
        return []
    for altered in [
        flip(args[2], 7),
        args[2][:-1],
        args[2] + b"\0",
        args[2][9:] + args[2][:9],
    ]:
        if altered != args[2]:
            lab.push(
                NAME, "reuse", *args[:2], altered, seat=1, refused="InvalidWeights()"
            )
            fixed(blank)
    if decision == "different":
        lab.push(NAME, "reuse", *args, seat=2, refused="NeedNewList()")
        fixed(blank)
        return []
    check(decision == "reuse", "unrecognized table")
    _, (event,) = lab.push(NAME, "reuse", *args, seat=2, preview=1)
    check(
        event["topics"] == [REUSED, hx(u(DAY, 32)), hx(root), hx(pairs(rows[DAY]))]
        and raw(event["data"]) == u(DAY - 1, 32),
        "different reference",
    )
    charge = lab.receipts[-1]
    fixed(after)
    lab.push(NAME, "reuse", *args, seat=1, refused="AlreadyInstalled()")
    fixed(after)
    return [charge]


def deliver(loaded, artifacts, decision, end=296):
    clock, pin, initial, lists, frames, paths = loaded
    check(clock.first_day == DAY - 1 and clock.slot_ms == 300000, "clock")
    weights = b"".join(u(e[6]) + bytes([e[2] + 2 * e[1]]) for e in lists[DAY])
    args = (paths[264][PLAN_KEY], paths[264][ROSTER_KEY], weights)
    installed = decision == "reuse"

    def proof(old, n, warm=False):
        return make_link(clock, lists, frames, paths, old, n, installed=warm)

    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, artifacts)
        deploy(lab, pin, initial)
        setup = totals(lab.receipts)
        check(lab.call(NAME, "authorized", DAY) == ZERO, "premature roster")
        lab.push(NAME, "reuse", *args, seat=2, refused="MissingAuthority()")
        first = proof(0, 264)
        start, support = replay.submit(lab, first, seat=1, contract=NAME, version=24)
        intro = totals([lab.receipts[-1]])
        new_root = frames[263][1][12]
        check(
            start[2] == 287
            and new_root == lab.call(NAME, "authorized", DAY)
            and new_root == frames[end - 1][1][11],
            "wrong authority",
        )
        after = table(lists[DAY], new_root, DAY - 1 if installed else 0)
        charges = []
        if decision != "full":
            charges = checked_reuse(lab, args, decision, after, lists, initial, paths)
        before = lab.call(NAME, "latest")
        wrong = proof(264, end, not installed)
        lab.push(
            NAME,
            "advance",
            replay.evidence(wrong),
            seat=2,
            refused="BadRoster()" if installed else "WrongRoster()",
        )
        check(lab.call(NAME, "latest") == before, "advance on bad table")
        second = proof(264, end, installed)
        last, tally = replay.submit(
            lab, second, seat=2 if not installed else 1, contract=NAME, version=24
        )
        charges.append(lab.receipts[-1])
        lab.push(
            NAME,
            "advance",
            replay.evidence(second),
            seat=1 if not installed else 2,
            refused="BadSequence()",
        )
        lab.push(NAME, "reuse", *args, seat=2, refused="MissingAuthority()")
        check(
            lab.call(NAME, "table", DAY) == after
            and lab.call(NAME, "observation", start[0][1]) == commitment(start)
            and lab.call(NAME, "observation", last[0][1]) == commitment(last),
            "different post-state",
        )
        out = report(lab)
        out.update(
            mode=decision,
            setup=setup,
            start=intro,
            update=totals(charges),
            observations=[observed(lab, point) for point in (start, last)],
            old_support=support,
            support=tally,
            old=hx(start[0][1]),
            end=hx(last[0][1]),
            observation=hx(commitment(last)),
            rows=hx(keccak(weights)),
            pairs=hx(pairs(lists[DAY])),
            prior=hx(pairs(lists[DAY - 1])),
        )
        print(
            decision,
            out["start"],
            out["update"],
            out["support"],
            out["end"],
            flush=True,
        )
        return out


def compare(loaded, artifacts, decision, end=296):
    full = deliver(loaded, artifacts, "full", end)
    tested = deliver(loaded, artifacts, decision, end)
    for field in (
        "runtime",
        "setup",
        "start",
        "observations",
        "old_support",
        "support",
        "old",
        "end",
        "observation",
        "rows",
        "pairs",
        "prior",
    ):
        check(full[field] == tested[field], "different " + field)
    if decision != "reuse":
        check(full["update"] == tested["update"], "fallback changed")
    return {
        "full": full,
        "candidate": tested,
        "saved": {k: full["update"][k] - tested["update"][k] for k in ("gas", "bytes")},
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "artifacts", "file"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    loaded = load(args.folder)
    details, _ = audit(args.folder, loaded)
    result = compare(loaded, args.artifacts, "old")
    result["inputs"] = details
    check(
        result["candidate"]["support"] == (88000, 106500, 106500, 0),
        "unmatched confirmation",
    )
    with args.file.open("x", encoding="utf-8") as out:
        json.dump(result, out, sort_keys=True, indent=2)
        out.write("\n")
    print(sha256(args.file.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
