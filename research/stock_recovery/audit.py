"""Check retained calldata and produce a small private summary of each rehearsal."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.evidence import receipts
from research.long_link.meter import fingerprint
from research.stock_index.__main__ import verify
from research.stock_index.ce import block_root, context
from research.stock_windows.select import DAY, FIRST, MS, verify_list
from tools.r19 import native_relay as wire
from tools.r19.compact import hx, read, tag, word
from tools.r19.compact_cost import RATE, SEE
from tools.r19.sepolia import raw

from .builder import LINK
from .meter import CLOCKS, event_fields
from .run import charge


def retained(work, row):
    name = f"transactions/{row['number']}.bin"
    check(row["dataFile"] == name, "wrong input name")
    data = (work / name).read_bytes()
    check(
        len(data) == row["size"] == row["zero"] + row["nonzero"]
        and data.count(0) == row["zero"]
        and row["gas"] <= row["gasLimit"] == RATE
        and hx(keccak(data)) == row["calldata"]
        and sha256(data).hexdigest() == row["sha256"],
        "wrong retained transaction",
    )
    return data


def commitment(state):
    return keccak(encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), state]))


def suffix(frames, selection):
    """Recompute the CE block roots, parent chain and opened states from the payload."""
    parent = raw(selection["parentRoot"])
    slot = selection["parentSlot"]
    height = selection["parent"]
    for block, state, _, _, _, txs in frames:
        height += 1
        c = context(block, height)
        current = int.from_bytes(c[:8], "big")
        check(
            not txs
            and current > slot
            and block[60:92] == parent
            and block[220:252] == commitment(state)
            and state[2] == height
            and state[3] == int.from_bytes(c[8:16], "big"),
            "different signed suffix",
        )
        slot, parent = current, block_root(block)
        if height == selection["target"]:
            check(
                slot == selection["targetSlot"]
                and parent == raw(selection["targetRoot"]),
                "wrong target block",
            )
    check(
        height == selection["support"]
        and slot == selection["supportSlot"]
        and parent == raw(selection["supportRoot"]),
        "wrong support block",
    )


def roster(entries, item, selection):
    weight, total, active, first = item["counts"]
    names = ("account", "active", "first", "keyId", "pubkey", "uncompressed", "weight")
    rows = [
        dict(
            zip(
                names,
                [hx(k) if isinstance(k, bytes) else k for k in entry],
                strict=True,
            )
        )
        for entry in entries
    ]
    day = item["day"]
    root = selection["roster"]
    verify_list(
        {
            "day": day,
            "root": root,
            "w": total,
            "x": active,
            "f": first,
            "entries": rows,
        },
        day,
        root,
    )
    participants = selection["participants"]
    seen = sum(
        r["weight"]
        for i, r in enumerate(rows)
        if r["active"] and (participants >> i) & 1
    )
    check(
        0 <= participants < 1 << len(rows)
        and weight == selection["weight"] <= seen
        and 3 * weight > max(2 * active, total - first),
        "insufficient tally",
    )


def inspect(data, item, selection, genesis, previous):
    prefix = keccak((item["action"] + "(bytes)").encode())[:4]
    (payload,) = decode(["bytes"], data[4:])
    (link,) = decode([LINK], payload)
    check(
        encode([LINK], [link]) == payload
        and prefix + encode(["bytes"], [payload]) == data,
        "noncanonical input",
    )
    state, parent = link[0][1], link[1][1]
    digest = commitment(state)
    start = raw(genesis)
    check(
        state[2] == selection["height"] == item["height"]
        and parent[2] == selection["parent"]
        and state[4] == selection["epoch"] == item["epoch"]
        and state[3] == FIRST * wire.DAY_MS + selection["slot"] * MS
        and item["day"] == selection["day"] == FIRST + selection["slot"] // DAY
        and state[1] == selection["rule"]
        and len(link[6]) == selection["frames"]
        and state[11] == raw(selection["roster"])
        and state[12] == raw(selection["next"])
        and tag("BlockRoot", word(1), digest, link[0][0]) == raw(selection["root"])
        and tag("BlockRoot", word(1), commitment(parent), link[1][0])
        == raw(selection["parentRoot"]),
        "wrong signed coordinates",
    )
    suffix(link[6], selection)
    roster(link[3], item, selection)
    stage = item["action"] == "prepare"
    fields = {"height": state[2], "stateCommitment": hx(digest), "timeMs": state[3]}
    logs, events = event_fields(selection, stage, fields)
    check(logs == item["logs"] and events == item["events"], "different receipt events")
    if stage:
        check(item["returnBytes"] == "0x", "unexpected return")
    else:
        check(
            item["acceptedState"] == hx(digest)
            and raw(item["returnBytes"])[:96]
            == state[0] + raw(selection["root"]) + digest,
            "different final state",
        )
    verify(link[2][0], start, 0, state[2], state[15])
    verify(link[2][1], raw(selection["root"]), state[2], parent[2], parent[15])
    if previous:
        check(
            previous["height"] == item["originHeight"]
            and previous["root"] == item["originRoot"]
            and previous["next"] == selection["roster"],
            "wrong preceding handover",
        )
        verify(link[7], raw(previous["root"]), previous["height"], state[2], state[15])
    else:
        check(
            not link[7] and item["originRoot"] == genesis and item["originHeight"] == 0,
            "wrong initial proof",
        )


def summarize(work, profile="y"):
    clock = CLOCKS[profile]
    report = read(work / "run.json")
    rows = report["transactions"]
    n = report["days"]
    end = report["terminal"]
    selections = report["route"]["handover"] + [end]
    check(
        report["bootstrap"] == hx(clock.pin)
        and report["receipts"] == receipts(rows)
        and len(rows) == 2 + 2 * (n + 1)
        and len(selections) == n + 1,
        "bad receipt inventory",
    )
    setup, ok, losses = rows[:2], rows[2::2], rows[3::2]
    for items, key in ((setup, "setup"), (ok, "success"), (losses, "duplicates")):
        check(charge(items) == report[key], "different gas or bytes")
    for row in setup:
        retained(work, row)
    (initial,) = setup[1]["logs"]
    check(
        setup[1]["runtimeHash"] == clock.runtime
        and initial["address"] == SEE
        and initial["topics"]
        == [hx(keccak(b"Authorized(uint32,bytes32,bytes32)")), hx(word(FIRST))]
        and raw(initial["data"])[:32] == raw(selections[0]["roster"]),
        "wrong initial grant",
    )
    genesis = hx(raw(initial["data"])[32:])
    previous = None
    switch = (n + 1) // 2
    if n:
        check(
            report["takeover"]["after"] == switch
            and report["takeover"]["nextEpoch"] == selections[switch]["epoch"],
            "wrong restart",
        )
    for i, (r, d, s) in enumerate(zip(ok, losses, selections, strict=True)):
        data = retained(work, r)
        check(
            data == retained(work, d)
            and r["status"] == 1
            and d["status"] == 0
            and not d["logs"]
            and r["sender"] != d["sender"]
            and r["seat"] == int(i >= switch) == 1 - d["seat"]
            and d["acceptedHeight"] == r["acceptedHeight"]
            and d["storageBeforeAndAfter"]
            and d["revertSelector"] == hx(keccak(b"BadLink()")[:4]),
            "wrong duplicate",
        )
        check(
            r["action"] == ("advance" if i == n else "prepare")
            and r["day"] == FIRST + i
            and r["acceptedHeight"] == (end["height"] if i == n else 0)
            and r["acceptedRoot"] == (end["root"] if i == n else genesis),
            "unexpected publication",
        )
        inspect(data, r, s, genesis, previous)
        previous = s
    missing = []
    if n:
        negative = read(work / "negative/run.json")
        attempts = negative["transactions"]
        check(
            negative["bootstrap"] == hx(clock.pin)
            and attempts[:2] == setup
            and negative["receipts"] == receipts(attempts),
            "different negative deployment",
        )
        for row in attempts:
            retained(work / "negative", row)
        for row, i in zip(attempts[2:], ([n, 1] if n >= 2 else [n]), strict=True):
            check(
                row["status"] == 0
                and not row["logs"]
                and row["acceptedHeight"] == 0
                and row["storageBeforeAndAfter"]
                and row["revertSelector"] == hx(keccak(b"BadRoster()")[:4])
                and row["calldata"] == ok[i]["calldata"],
                "different ungranted request",
            )
            missing.append(row["gas"])
        check(missing == report["missingAuthority"]["gas"], "different refusal totals")
    return {
        k: report[k]
        for k in (
            "days",
            "slot",
            "tipSha256",
            "historySha256",
            "indexSha256",
            "takeover",
            "setup",
            "success",
            "duplicates",
            "controls",
            "wallMs",
            "scanMs",
            "selectionMs",
        )
    } | {
        "terminal": {
            k: end[k]
            for k in (
                "root",
                "height",
                "epoch",
                "slot",
                "weight",
                "participants",
                "rule",
                "elapsedMs",
                "afterDayStartMs",
                "supportSlot",
            )
        },
        "publishGas": ok[-1]["gas"],
        "acceptedState": ok[-1]["acceptedState"],
        "peakInputBytes": max(r["size"] for r in ok),
        "runSha256": sha256((work / "run.json").read_bytes()).hexdigest(),
        "receiptSha256": ok[-1]["receiptSha256"],
        "priorRefusalGas": missing,
        "receiptsSha256": report["receipts"]["orderedSha256"],
        "inputHashesSha256": fingerprint([r["calldata"] for r in ok]),
        "lateSteps": sum(len(s["steps"]) > 1 for s in selections),
        "peakFrames": max(s["frames"] for s in selections),
        "counts": [list(c) for c in sorted({tuple(r["counts"]) for r in ok})],
        "skippedThroughEndpoint": end["slot"] - end["height"],
        "skippedInSuffixes": sum(
            s["supportSlot"] - s["targetSlot"] + 1 - s["frames"] for s in selections
        ),
    }


def stable(run):
    """Exclude only local timings and the digest of the file containing them."""
    values = {
        k: v
        for k, v in run.items()
        if k not in {"wallMs", "scanMs", "selectionMs", "runSha256"}
    }
    if values.get("takeover"):
        values["takeover"] = {k: v for k, v in values["takeover"].items() if k != "ms"}
    return values


def compare(actual, baseline):
    check(
        actual["bootstrap"] == baseline["bootstrap"]
        and actual["runtime"] == baseline["runtime"],
        "different verifier",
    )
    expected = [stable(r) for r in baseline["runs"]]
    for run in actual["runs"]:
        check(stable(run) in expected, "different rehearsal")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("work", type=Path, nargs="+")
    parser.add_argument("--profile", choices=("y", "z"), default="y")
    parser.add_argument(
        "--compare", type=Path, help="require each run to match a reference summary"
    )
    args = parser.parse_args()
    clock = CLOCKS[args.profile]
    result = {
        "bootstrap": hx(clock.pin),
        "runtime": clock.runtime,
        "runs": [summarize(d, args.profile) for d in args.work],
    }
    if args.compare:
        compare(result, read(args.compare))
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
