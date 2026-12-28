"""Compare an ordinary restart with suffix reuse using three fresh local Prague chains."""

import json
from time import sleep

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import PIN
from research.long_link.meter import ZERO, attest, local, mutated, refuses
from research.long_link.run import epochs
from research.long_slim.run import (
    FIRST, SLIM, Reopen, controls, fail_midway, growth, logs, offset, participation, public, roster, slot,
)
from tools.r19 import native_relay as wire, recovery_cost as rc
from tools.r19.compact import hx
from tools.r19.compact_cost import SEE, Local, send_update, tx_record
from tools.r19.sepolia import calldata, raw

REUSE = "0x2017c8cb0d029132e4770f500cce9ace7f39757d5abc76312da5203f865a5c89"
EVENT = hx(keccak(b"Reused(bytes32,bytes32,uint32,uint32,bytes32)"))
FIRST_MISSING = FIRST + 8
END = FIRST + 30
HISTORY = "0xb7f7946c970a1eb86b8b6f7afd1633c35bcb873d05234ce94eddfc1c251bcf33"


def helper(v, out):
    rpc = v.rpc
    check(rpc("eth_chainId") == hex(31337), "wrong chain")
    sender = rpc("eth_accounts")[0]
    check(rpc("eth_getTransactionCount", sender, "latest") == "0x2", "unexpected creator nonce")
    address = hx(keccak(b"\xd6\x94" + raw(sender) + b"\x02")[-20:])
    artifact = json.loads((out / "ReuseHistory.sol/ReuseHistory.json").read_bytes())
    data = artifact["bytecode"]["object"]
    deploy = {"from": sender, "data": data, "gas": hex(rc.RATE)}
    check(hx(keccak(raw(rpc("eth_call", deploy, "latest")))) == HISTORY, "unexpected reader")
    tid = rpc("eth_sendTransaction", deploy)
    for _ in range(100):
        r = rpc("eth_getTransactionReceipt", tid)
        if r:
            break
        sleep(0.05)
    check(r and r["status"] == "0x1" and r["from"] == sender and r["transactionHash"] == tid
          and r["contractAddress"] == address and not r["logs"]
          and rpc("eth_getBlockByNumber", r["blockNumber"], False)["hash"] == r["blockHash"]
          and hx(keccak(raw(rpc("eth_getCode", address, "latest")))) == HISTORY, "reader deployment")
    v.receipts.append(tx_record(r, "history", data))
    return address


def preview(v, data, seat):
    request = {"gas": hex(rc.RATE), "from": v.rpc("eth_accounts")[seat], "to": SEE, "data": data}
    return raw(v.rpc("eth_call", request, "latest"))


def step(v, b, epoch, stage, seat, data=None):
    tag, prior = rc.origin(v)
    encoded, old, row = rc.from_archive(b, v, epoch, stage)
    check(data is None or encoded == data, "preview changed")
    before, receipt = send_update(v.rpc, encoded, seat)
    weights = rc.verify_logs(b, receipt, b.records[epoch], stage, tag)
    now, tip = rc.origin(v)
    day = row["day"]
    if stage:
        check(not before and (tag, prior) == (now, tip), "prepared checkpoint was published")
        check(v.call("authorized", day + 1) == ZERO, "early authority")
        check(rc.progress(v, day + 1) == (row["height"], raw(row["root"]), raw(b.lists[day + 1]["root"])),
              "incorrect private step")
        roster(v, b, day + 1)
    else:
        check(tag != now and decode([v.output], before)[0] == tip, "publication result")
        check(tip[:10] == (
            raw(row["network"]), raw(row["root"]), raw(row["stateCommitment"]), epoch, epoch * 8,
            row["height"], row["timeMs"], row["rule"], b.start[4][row["rule"] - 1],
            raw(b.lists[day]["root"]),
        ), "unexpected checkpoint")
        public(v, b, day - FIRST, False)
    roster(v, b, day)
    item = tx_record(receipt, "prepare" if stage else "advance", encoded)
    item.update(growth(v.rpc, item["tx"]))
    item.update(epoch=epoch, old=old, selected=row["height"], accepted=tip[5], root=hx(tip[1]),
                weights=weights, masks=participation(v, epoch), logs=logs(receipt), preview=hx(before))
    return item


def request(v, b, old_scope, reader):
    tag, head = rc.origin(v)
    check(head[5] == 2016 and head[1] == raw(b.row(2016)["root"]), "not the shorter publication")
    row = b.row(b.records[1077]["height"])
    check(row["height"] == 8616 and row["day"] + 1 == END, "wrong endpoint")
    proof = b.history(head[5], row["height"])
    check(proof[34:66] == head[1] and len(proof) == 615, "wrong successor")
    return tag, old_scope, END, wire.state(row["state"]), proof, reader


def invalid(v, b, args):
    tag, origin, _, state, proof, _ = args
    cases = [
        ("stale scope", 0, origin, "BadSequence"),
        ("wrong certified scope", 1, keccak(origin), "BadSequence"),
        ("live scope as origin", 1, tag, "BadSequence"),
        ("already public", 2, FIRST + 7, "BadSequence"),
        ("absent preparation", 2, END + 1, "BadSequence"),
        ("wrong reader", 5, SEE, "BadSequence"),
        ("wrong next roster", 3, mutated(state, 12, ZERO), "BadSequence"),
        ("wrong state", 3, mutated(state, 0, ZERO), "WrongState"),
        ("no ancestry", 4, b"", "BadWitness"),
        ("identity", 4, b"\x01\x00", "WrongAncestor"),
        ("day six", 4, b.history(1728, 8616), "WrongHistory"),
        ("prior height", 4, b.history(2015, 8616), "WrongHistory"),
        ("private predecessor", 4, b.history(1992, 8616), "WrongHistory"),
        ("publication target", 4, b.history(2016, 8640), "WrongHistory"),
        ("changed parent", 4, proof[:34] + ZERO + proof[66:], "WrongHistory"),
        ("truncated", 4, proof[:-1], "BadWitness"),
    ]
    mined = []
    for label, i, value, error in cases:
        bad = mutated(args, i, value)
        refuses(v, "reuse", bad, error + "()", 1)
        if label in ("no ancestry", "prior height"):
            failure = fail_midway(v, calldata(v.contract, "reuse", *bad), 1)
            failure["action"] = label
            mined.append(failure)
    public(v, b, 7, False)
    check(rc.origin(v)[0] == tag, "failed call changed scope")
    return {r[0]: r[-1] for r in cases}, mined


def restore(v, b, args, saved):
    tag, origin = args[:2]
    data = calldata(v.contract, "reuse", *args)
    result, receipt = send_update(v.rpc, data, 1)
    check(not result and rc.origin(v)[0] == tag, "changed checkpoint")
    expected = dict(address=SEE, topics=[EVENT, hx(tag), hx(origin)],
                    data=hx(rc.word(FIRST_MISSING) + rc.word(END) + saved[END][1]))
    check(logs(receipt) == [expected], "unexpected reuse log")
    item = tx_record(receipt, "reuse", data)
    item.update(growth(v.rpc, item["tx"]))
    item.update(logs=logs(receipt), witnessBytes=len(args[4]), witnessHash=hx(keccak(args[4])))
    # Require that the only EVM writes at the verifier are the private scope tags.
    trace = v.rpc("debug_traceTransaction", item["tx"],
                  {"tracer": "prestateTracer", "tracerConfig": {"diffMode": True}})
    for phase, required in (("pre", origin), ("post", tag)):
        storage = trace[phase][SEE]["storage"]
        written = {int(k, 16): int(value, 16) for k, value in storage.items()}
        check(written == {offset(day, slot(v, "steps")): int.from_bytes(required, "big")
                          for day in saved}, "unexpected storage delta")
    refuses(v, "reuse", args, "BadSequence()")
    return item


def run(source, folder, kind):
    check(kind in ("slim", "rebuild", "reuse"), "unknown comparison")
    optimized = kind == "reuse"
    out = folder / "work/foundry-out"
    rows, losses, negatives = [], [], []
    refused = {}
    b = Reopen(source)
    with local() as rpc:
        v = Local(b, rpc, 0, out, recovery=True)
        runtime = hx(keccak(raw(rpc("eth_getCode", SEE, "latest"))))
        check(runtime == (SLIM if kind == "slim" else REUSE), "different runtime")
        reader = None if kind == "slim" else helper(v, out)
        origin, genesis = rc.origin(v)
        check(v.pin == raw(PIN) and genesis[5] == 0, "wrong genesis")
        public(v, b, 0, False)
        for index, epoch in enumerate(epochs(30)[:-1]):
            data = None
            if index == 12:
                # A sees a viable step, then B rebuilds from the public checkpoint and progress.
                data = rc.from_archive(b, v, epoch, True)[0]
                check(not preview(v, data, 0), "unexpected prepare return")
                b = Reopen(source)
            rows.append(step(v, b, epoch, True, int(index >= 12), data))
            if data:
                losses.append(rc.duplicate(v, data, 1, True))
        public(v, b, 0, True)
        saved = {d: rc.progress(v, d) for d in range(FIRST_MISSING, END + 1)}
        masks = [participation(v, e) for e in epochs(30)[:-1]]
        terminal = rc.from_archive(b, v, 1080, False)[0]
        expected = preview(v, terminal, 1)
        check(decode([v.output], expected)[0][5] == 8640, "old preview")
        rows.append(step(v, b, 252, False, 0))
        tag, short = rc.origin(v)
        losses.append(rc.duplicate(v, terminal, 0, True))
        check(rc.origin(v) == (tag, short), "stale publication changed state")
        stale = decode(["bytes"], raw(terminal)[4:])[0]
        check(stale[:32] == origin, "wrong original scope")
        refuses(v, "advance", (tag + stale[32:],), "BadSequence()", 1)
        public(v, b, 7, False)

        b = Reopen(source)
        if reader:
            # Derive the old tag from the mined Prepared event after the restart.
            event = rpc("eth_getTransactionReceipt", rows[29]["tx"])["logs"][-1]
            check(event["topics"][0] == rc.PREPARED and raw(event["topics"][1]) == origin, "old scope")
            args = request(v, b, raw(event["topics"][1]), reader)
            if optimized:
                refused, negatives = invalid(v, b, args)
                refuses(v, "advance", (tag + stale[32:],), "BadSequence()", 1)
                rows.append(restore(v, b, args, saved))
        if not optimized:
            for epoch in epochs(30)[7:-1]:
                rows.append(step(v, b, epoch, True, 1))
                if reader and epoch == 285:
                    # Existing live work has priority over any reuse request.
                    refuses(v, "reuse", args, "BadSequence()", 0)
                    refused["live preparation"] = "BadSequence"
        public(v, b, 7, True)
        check(rc.origin(v) == (tag, short), "advance happened too early")
        check(all(rc.progress(v, d) == s for d, s in saved.items()), "private path mismatch")
        check([participation(v, e) for e in epochs(30)[:-1]] == masks, "observation mismatch")
        for day in range(FIRST, END + 1):
            roster(v, b, day)
        # Late publisher rebuilds using only public inputs and live progress.
        b = Reopen(source)
        final = rc.from_archive(b, v, 1080, False)[0]
        check(decode(["bytes"], raw(final)[4:])[0] == tag + stale[32:], "different signed evidence")
        controls(v, b, final, False, tag, 0, True, False)
        rows.append(step(v, b, 1080, False, 0, final))
        check(rows[-1]["preview"] == hx(expected), "final checkpoint differs")
        if reader:
            refuses(v, "reuse", args, "BadSequence()")
            refused["already published"] = "BadSequence"
        by_hash = v.receipts + rows + losses + negatives
        attest(rpc, by_hash)
        ordered = []
        for r in sorted(by_hash, key=lambda row: row["number"]):
            tx = rpc("eth_getTransactionByHash", r["tx"])
            ordered.append({key: tx[key] for key in ("input", "from", "to")})
            check(hx(keccak(raw(tx["input"]))) == r["calldata"] and tx["from"] == r["sender"]
                  and len(raw(tx["input"])) == r["size"], "different mined payload")
        check(all(growth(rpc, loss["tx"])["changed"] == 0 for loss in losses), "race changed verifier")
        (folder / f"{kind}-calls.json").write_bytes(json.dumps(ordered).encode())
        summary = dict(rows=rows, deployments=v.receipts, losses=losses, controls=negatives, rejections=refused,
                       runtime=runtime, checkpoint=rows[-1]["root"])
        (folder / f"{kind}.json").write_bytes(json.dumps(summary, indent=2).encode())
        print(kind, sum(r["gas"] for r in rows), [r["gas"] for r in rows[-2:]], flush=True)
        return summary
