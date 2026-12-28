"""Replay after an idle interval on a private chain with explicit destination times."""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check, num, parse
from research.r20.day_one import totals
from research.r20.model import START, STEP, ZERO
from research.r20_resume.archive import CONTROLLER, payload
from research.r20_resume.host import mine
from research.r20_turn64.__main__ import save
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import STATE, hx, raw

from .build import NAME, previous, verify

# One transaction every 12 simulated seconds. Zero mempool or network time.
BLOCK = 12
A = 264
E = 6064
ANCHOR = START // 1000


def when(slot):
    return ANCHOR + slot * (STEP // 1000)


def view(rpc, signature, *args):
    data = keccak(signature.encode())[:4] + b"".join(args)
    return raw(rpc("eth_call", {"to": CONTROLLER, "data": hx(data)}, "latest"))


def absence(rpc, root):
    return view(rpc, "observation(bytes32)", root) == ZERO


def progress(rpc, source, n):
    last, final = source["publications"]
    current = final if n == E else last
    latest = decode([STATE], view(rpc, "latest()"))[0]
    check(
        latest[-1] == 31
        and latest[4] == latest[5] == current["to"]
        and hx(latest[1]) == current["root"]
        and num(view(rpc, "lastHeight()")) == current["to"],
        "unexpected published checkpoint",
    )
    for pub in (last, final):
        key = view(rpc, "observation(bytes32)", raw(pub["root"]))
        expected = raw(pub["commitment"]) if pub["to"] <= n else ZERO
        check(key == expected, "wrong archived commitment")
    actual = decode([STATE], view(rpc, "frontier()"))[0]
    check(
        n == actual[4] == actual[5] and num(view(rpc, "supportedSlot()")) == n + 23,
        "wrong authority cursor",
    )
    if A < n < E:
        check(absence(rpc, actual[1]), "published a staging record")


def inspect(folder, run_pin, tree, seats):
    spec = verify(tree, seats, 31)
    data = (folder / "run.json").read_bytes()
    check(sha256(data).hexdigest() == run_pin, "wrong signed run")
    source = parse(data)
    check(
        source["profile"] == "seed"
        and source["version"] == 31
        and [p["to"] for p in source["publications"]] == [A, E]
        and [p["slot"] for p in source["frontiers"]]
        == [*(A + i * 288 for i in range(21)), E]
        and source["publications"][-1]["from"] == A,
        "wrong application selection",
    )
    check(
        all(
            source["runtime"][k] == "0x" + item["runtime"]
            for k, item in spec["sizes"].items()
        ),
        "different bytecode",
    )
    # Check all requests. The separately measured refusal probes are omitted from this delivery.
    planned = [(row, payload(folder, row)) for row in source["receipts"]]
    good = [pair for pair in planned if pair[0]["accepted"]]
    check(
        totals([r for r, _ in good]) == source["costs"]["success"]
        and good[-1][0]["action"] == NAME + ".catchUp",
        "terminal",
    )
    return spec, source, good


def replay(rpc, spec, source, good, cold):
    check(
        rpc("eth_chainId") == hex(31337) and rpc("eth_blockNumber") == "0x0",
        "fresh lab required",
    )
    address = rpc("eth_accounts")[:3]
    nonces = [0, 0, 0]
    reached = 0
    after = []
    at = ANCHOR
    resume_at = when(E + 23)
    markers = [r["slot"] for r in source["frontiers"] for _ in source["stops"]]
    signed = {NAME + "." + m for m in ("prepare", "advance", "handover", "catchUp")}
    for n, (original, data) in enumerate(good, 1):
        actor = original["seat"]
        entry = dict(original, nonce=nonces[actor], number=n)
        check(
            actor in (0, 1, 2)
            and entry["sender"] == address[actor]
            and 0 < entry["gas"] <= 16_000_000
            and entry["size"] <= 125000,
            "input",
        )
        nonces[actor] += 1
        if reached == A and cold:
            at = max(at, resume_at)
        if entry["action"] in signed:
            target = markers.pop(0)
            at = max(at, when(target + 23))
        at += BLOCK
        rpc("evm_setNextBlockTimestamp", at)
        receipt = mine(rpc, entry, data)
        block = rpc("eth_getBlockByNumber", hex(n), False)
        check(
            receipt["blockHash"] == block["hash"] and int(block["timestamp"], 16) == at,
            "clock",
        )
        if entry["contract"]:
            image = raw(rpc("eth_getCode", entry["contract"], hex(n)))
            k = entry["action"].split(".")[0]
            check(
                keccak(image).hex() == spec["sizes"][k]["runtime"],
                "incorrect deployment",
            )
        if reached:
            after.append(
                {
                    k: entry[k]
                    for k in ("gas", "size", "calldata", "action", "sender", "logsHash")
                }
                | {"at": at}
            )
        if entry["action"] == NAME + ".advance":
            reached = A
            left = at
        elif entry["action"] == NAME + ".handover":
            reached += 288
        elif entry["action"] == NAME + ".catchUp":
            check(reached == 6024, "missing old-set handover")
            reached = E
        if reached:
            progress(rpc, source, reached)
    check(reached == E and not markers and after[0]["at"] > left, "unfinished")
    check(sum(r["action"] == NAME + ".handover" for r in after) == 20, "handover count")
    check(
        all(absence(rpc, raw(r["root"])) for r in source["frontiers"][1:-1]),
        "staged observation found",
    )
    due = [r for r in after if r["at"] > resume_at]
    if cold:
        check(
            due == after and after[0]["at"] == resume_at + BLOCK,
            "unexpected activity while idle",
        )
    else:
        check(len(due) == len(source["stops"]), "handover delayed")
    return {
        "lastPublication": left,
        "supportAvailable": resume_at,
        "firstCallAfterA": after[0]["at"],
        "idleSeconds": after[0]["at"] - left,
        "publishedAt": at,
        "postSupportSeconds": at - resume_at,
        "stateAgeSeconds": at - when(E),
        "postSupport": totals(due),
        "allAfterA": totals(after),
        "deliveries": after,
    }


def main(folder, pin, tree, work, seats):
    original, source, good = inspect(folder, pin, tree, seats)
    previous.fresh(work, [folder, tree])
    output = {
        "profile": pin,
        "seats": seats,
        "stops": source["stops"],
        "spacingSeconds": BLOCK,
    }
    for tag in ("cold", "prepared"):
        with chain(timestamp=ANCHOR) as rpc:
            data = replay(rpc, original, source, good, tag == "cold")
        output[tag] = data
        print(tag, {k: v for k, v in data.items() if k != "deliveries"}, flush=True)
    for a, b in zip(
        output["cold"]["deliveries"], output["prepared"]["deliveries"], strict=True
    ):
        check({**a, "at": b["at"]} == b, "different work")
    print("verified", save(work / "schedule.json", output), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("pin")
    cli.add_argument("build", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("seats", type=int, choices=(256, 1024))
    args = cli.parse_args()
    main(
        args.folder.resolve(),
        args.pin,
        args.build.resolve(),
        args.work.resolve(),
        args.seats,
    )
