"""Reconcile a frozen local run with the signed source and the published call journal."""

import argparse
import json
from hashlib import sha256
from itertools import pairwise
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.shs_quorum.report import ARGS, DELIVER, reconcile, totals
from tools.r19.daily_cost import hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import ADVANCED, NATIVE_STATE, NIC
from tools.r19.shs_link_cost import ENDORSED

from .__main__ import APP, READ, REFUSALS, STAGED, VERIFIED, reason_for
from .profiles import Trial
from .resume import encode_tail, same_tail


def floor(row):
    """Prague EIP-7623 floor, including intrinsic gas. This is not an extra charge."""
    n = row["size"]
    check(0 <= row["nonzero"] <= n, "nonzero count")
    cost = 21_000 + 10 * (n + 3 * row["nonzero"])
    check(row["gas"] >= cost, "below the input floor")
    return cost


def log_hash(logs):
    return hx(keccak(encode(["(address,bytes32[],bytes)[]"], [logs])))


def delivery(data, claim, wire):
    check(data[:4] == DELIVER, "missing application call")
    params = decode(ARGS, data[4:])
    check(
        encode(ARGS, params) == data[4:] and params[1:] == (claim, 36, 1),
        "wrong application claim",
    )
    return wire.selector("votes") + params[0]


def frames(rows, calls, report, source, trial, weights):
    """Check terminal logs and the accumulated weight reported for each contiguous slice."""
    roots = source["roots"]
    expected = report["addresses"]
    bridge, app = expected[trial.bridge], expected[APP]
    e, t = roots[296], roots[312]
    fields = source["meta"][0][0]
    state = keccak(
        encode(["bytes32", NATIVE_STATE], [keccak(b"6529.State.v2"), fields])
    )
    check(
        report["state"] == hx(state)
        and report["selected"] == hx(e)
        and report["target"] == hx(t)
        and report["manifest"] == hx(source["manifest"]),
        "unexpected endpoint",
    )
    actual = []
    for idx, row in enumerate(rows):
        tx = calls[row["number"] - 1]
        wire = raw(tx["input"])
        end = idx == len(rows) - 1
        slot = row["slot"]
        head = roots[slot]
        logs = []
        if end:
            check(
                slot == 320 and row["action"] == APP + ".deliver" and tx["to"] == app,
                "finish",
            )
            method = "votes"
            wire = delivery(wire, source["claim"], trial.wire)
        else:
            name, method = row["action"].split(".")
            check(name == trial.bridge and tx["to"] == bridge, "wrong link")
        args = trial.wire.readback(method, wire)
        if method == "votes":
            digest, start, voters, _, sigs = trial.expand(
                args, source["frames"][slot - 312]
            )
            stop = start + len(sigs)
            check(
                digest == head
                and start == row["offset"]
                and len(sigs) == row["checked"],
                "wrong page",
            )
            weight = sum(weights[n] for n in voters[:stop])
            logs.append(
                (
                    bridge,
                    [raw(VERIFIED), head],
                    encode(["uint32", "uint32", "uint64"], [start, stop, weight]),
                )
            )
        else:
            target = roots[304] if slot == 311 else t
            logs.append(
                (bridge, [raw(STAGED), head, e, target], encode(["uint64"], [slot]))
            )
        if end:
            logs.extend(
                [
                    (
                        bridge,
                        [raw(ENDORSED), e, t],
                        encode(
                            ["uint64", "uint64"],
                            [source["weights"][38], source["weights"][39]],
                        ),
                    ),
                    (
                        bridge,
                        [raw(ADVANCED), e, (296).to_bytes(32, "big")],
                        encode(["bytes32", "uint64"], [state, fields[3]]),
                    ),
                    (
                        app,
                        [raw(READ), e, NIC[3:35]],
                        encode(["int128", "uint64"], [36, 1]),
                    ),
                ]
            )
        check(tx["logHash"] == log_hash(logs), "different log commitment")
        actual.append((method, slot, wire))
    expected_actions = trial.calls(source, report["size"])
    if trial.sliced:
        check(list(expected_actions) == actual, "different slices")
    else:
        same_tail(expected_actions, actual)
    return actual


def handoff(h, rows, actions, source):
    if h is None:
        check(
            all(a["seat"] != b["seat"] for a, b in pairwise(rows)),
            "sender order",
        )
        return
    pos = h["after"]
    check(0 < pos < len(rows), "handoff position")
    check(
        h["head"] == hx(source["roots"][316])
        and rows[pos]["slot"] == 316
        and rows[pos]["offset"] == h["offset"]
        and h["replacement"] == 3 - h["stopped"]
        and all(r["seat"] == h["stopped"] for r in rows[:pos])
        and all(r["seat"] == h["replacement"] for r in rows[pos:]),
        "different takeover",
    )
    check(
        h["calls"] == len(rows) - pos
        and h["nextSha256"] == sha256(actions[pos][2]).hexdigest()
        and h["tailSha256"] == sha256(encode_tail(actions[pos:])).hexdigest(),
        "different handoff bytes",
    )


def audit(work, trial, source, weights):
    report = json.loads((work / "result.json").read_bytes())
    raw_calls = (work / "calls.jsonl").read_bytes()
    check(
        sha256(raw_calls).hexdigest() == report["callsSha256"]
        and report["linkSha256"] == sha256(source["evidence"]).hexdigest()
        and report["profile"] == trial.version
        and report["seats"] == trial.seats,
        "different run",
    )
    check(
        report["score"] == 36
        and report["raters"] == 1
        and report["omitted"] == source["omitted"]
        and report["absentWeight"] == weights[source["omitted"]]
        and report["weights"] == {str(k): v for k, v in source["weights"].items()}
        and report["late"] == {str(k): v for k, v in source["late"].items()},
        "different source",
    )
    calls = [json.loads(line) for line in raw_calls.splitlines()]
    receipts = report["receipts"]
    owners = {}
    for idx, (row, tx) in enumerate(zip(receipts, calls, strict=True), 1):
        # Prefix events use a different, decoded representation.
        simple = {k: v for k, v in row.items() if k != "events" or "recipient" in row}
        reconcile(simple, tx, idx)
        check(
            owners.setdefault(row["seat"], row["sender"]) == row["sender"],
            "different sender",
        )
        check(
            int(tx["gas"], 16) <= 16_000_000 and row["size"] <= 125_000, "over limits"
        )
    check(len({owners[1], owners[2]}) == 2, "no second relay")
    m = report["metrics"]
    prefix = receipts[: m["prefix"]["calls"]]
    actions = [r["action"] for r in prefix]
    companion = report.get("companionSha256")
    if companion is not None:
        from research.short_prefix import COMPANIONS

        check(
            companion == COMPANIONS[trial.seats]
            and actions.count("BlsWindow.startProofs") == 1
            and actions.count("BlsWindow.complete") == 1
            and "BlsWindow.relay" not in actions
            and "ShortProofs" in report["addresses"],
            "different old authority proof",
        )
    else:
        check(
            "BlsWindow.relay" in actions
            and "BlsWindow.startProofs" not in actions
            and "ShortProofs" not in report["addresses"],
            "incomplete old replay",
        )
    start = 0
    for name in ("prefix", "enrollment", "reader"):
        stop = start + m[name]["calls"]
        phase = receipts[start:stop]
        check(
            phase and totals(phase) == m[name] and all(r["accepted"] for r in phase),
            "setup costs",
        )
        start = stop
    success = [r for r in receipts[start:] if r["accepted"]]
    failed = [r for r in receipts[start:] if not r["accepted"]]
    voted = [r for r in success if "offset" in r]
    preparation = [r for r in success if "offset" not in r]
    for phase, name in [
        (success, "update"),
        (failed, "refusals"),
        (voted, "voting"),
        (preparation, "frames"),
    ]:
        check(totals(phase) == m[name], "different charges")
    check(
        len(preparation) == 10
        and sum(r["checked"] for r in voted) == 9 * (trial.seats // 8) - 1
        and max(r["gas"] for r in success) == m["maxGas"]
        and max(r["size"] for r in success) == m["maxBytes"],
        "incomplete delivery",
    )
    check(
        [r["action"] for r in failed] in (list(REFUSALS), ["duplicate-terminal"])
        and all(reason_for(trial, r["action"]) == r["expectedError"] for r in failed)
        and receipts[-1] == failed[-1]
        and failed[-1]["seat"] != success[-1]["seat"]
        and failed[-1]["calldata"] == success[-1]["calldata"],
        "refusal journal",
    )
    actions = frames(success, calls, report, source, trial, weights)
    h = report["handoff"]
    handoff(h, success, actions, source)
    return {
        "profile": trial.version,
        "companionSha256": companion,
        "seats": trial.seats,
        "state": report["state"],
        "selected": report["selected"],
        "manifest": report["manifest"],
        "target": report["target"],
        "linkSha256": report["linkSha256"],
        "bootstrap": report["bootstrap"],
        "size": report["size"],
        "handoff": None
        if h is None
        else {k: v for k, v in h.items() if k != "rebuildMs"},
        "omitted": report["omitted"],
        "absentWeight": report["absentWeight"],
        "weights": report["weights"],
        "late": report["late"],
        "metrics": m,
        "successfulInputSha256": sha256(
            b"".join(raw(r["calldata"]) for r in success)
        ).hexdigest(),
        "voteCallsAtFloor": sum(floor(r) == r["gas"] for r in voted),
        "voteFloor": sum(floor(r) for r in voted),
        "updateFloor": sum(floor(r) for r in success),
        "duplicateGas": failed[-1]["gas"],
        "signatures": 18 + sum(r["checked"] for r in voted),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("seats", type=int)
    p.add_argument("archive", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("work", type=Path, nargs="+")
    p.add_argument("--compare", type=Path)
    p.add_argument("--sliced", action="store_true")
    args = p.parse_args()
    trial = Trial(args.seats, args.sliced)
    source = trial.package(args.archive)
    roster = json.loads((args.archive / "rosters.json").read_bytes())[1]
    weights = [r["weight"] for r in roster["entries"]]
    check(
        len(weights) == args.seats and sum(weights) == source["weights"][37],
        "different list",
    )
    results = [audit(work, trial, source, weights) for work in args.work]
    if args.compare:
        published = json.loads(args.compare.read_bytes())
        check(all(row in published for row in results), "unmatched replay")
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(results, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
