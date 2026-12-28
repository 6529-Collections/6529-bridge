"""Measure multi-transaction recovery with one published checkpoint on local Anvil.

The reader can be restarted from the public archive after any prepared day.
Every delivery is previewed by the other sender. All state and receipts live
only on the temporary Prague chain. No provider or wallet option is accepted.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter, sleep

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from . import native_relay as wire
from .compact import Builder, hx
from .compact_cost import Local, RATE, SEE, elapsed, send_update, tx_record
from .daily_cost import chain
from .sepolia import calldata, raw


ZERO = bytes(32)
SEQUENCE = hx(keccak(b"BadSequence()")[:4])
ADVANCED = hx(keccak(b"Advanced(bytes32,uint64,bytes32,uint64)"))
PREPARED = hx(keccak(b"Prepared(bytes32,uint32,bytes32,bytes32)"))
REALIZED = hx(keccak(b"Realized(uint64,bytes32,bytes32,bytes32)"))
JUSTIFIED = hx(keccak(b"Justified(uint64,bytes32,uint64,uint64,uint64,uint64)"))
AUTHORIZED = hx(keccak(b"Authorized(uint32,bytes32,bytes32)"))


def origin(v):
    """Recompute the expected scope independently of the contract getter."""
    state = v.latest()
    computed = keccak(encode(
        ["uint256", "address", "bytes32", v.output],
        [31337, SEE, v.pin, state],
    ))
    check(v.call("scope") == computed != ZERO, "unbound progress")
    return computed, state


def word(n):
    return n.to_bytes(32, "big")


def progress(v, day):
    return decode(["uint64", "bytes32", "bytes32"], v.call("progress", day))


def from_archive(b, v, epoch, staging):
    """Build using the contract's current published and prepared state only."""
    scope, accepted = origin(v)
    rec = b.records[epoch]
    row = b.row(rec["height"])
    day = row["day"]
    limit = int.from_bytes(v.call("publishedThrough"), "big")
    if day <= limit:
        height = accepted[5]
    else:
        height, root, roster = progress(v, day)
        check(height > accepted[5] and b.row(height)["root"] == hx(root), "missing predecessor")
        check(b.lists[day]["root"] == hx(roster), "unrecognized prepared list")
    installed = set()
    for d in (day, day + 1):
        key = v.call("installed", d)
        if key != ZERO:
            check(b.lists[d]["root"] == hx(key), "installed roster mismatch")
            installed.add(d)
    link = b.link(height, epoch, installed)
    if staging:
        check(day + 1 > limit and wire.state(row["state"])[12] != ZERO, "no new handover")
        data = calldata(v.contract, "prepare", scope, [link])
    else:
        data = calldata(v.contract, "advance", scope + b.encode([link]))
    return data, height, row


def verify_logs(b, tx, record, staging, tag):
    """Check each event against the selected, terminal and old-day states."""
    row = b.row(record["height"])
    e, day = row["epoch"], row["day"]
    t = b.row(record["seenAtHeight"])
    parent = b.row(t["height"] - 1)
    successor = wire.state(row["state"])[12]
    expected = [REALIZED, JUSTIFIED]
    if successor != ZERO:
        expected.append(AUTHORIZED)
    expected.append(PREPARED if staging else ADVANCED)
    events = tx["logs"]
    check(len(events) == len(expected), "unexpected event count")
    votes = None
    for i, log in enumerate(events):
        check(log["address"] == SEE and log["transactionHash"] == tx["transactionHash"]
              and log["blockHash"] == tx["blockHash"] and int(log["logIndex"], 16) == i
              and not log["removed"], "disconnected event")
        kind, *indexed = log["topics"]
        body = raw(log["data"])
        check(kind == expected[i], "wrong event order")
        if kind == REALIZED:
            check(indexed == [hx(word(e)), row["root"]] and body == raw(parent["root"]) + raw(t["root"]),
                  "incorrect finality evidence")
        elif kind == JUSTIFIED:
            check(indexed == [hx(word(e + 2)), t["root"]], "incorrect target")
            votes = decode(["uint64"] * 4, body)
            roster = b.lists[day]
            weight, total, active, first = votes
            check((total, active, first) == (roster["w"], roster["x"], roster["f"])
                  and 6 * weight > 2 * max(2 * active, total - first), "wrong native weight")
        elif kind == AUTHORIZED:
            check(indexed == [hx(word(day + 1)), hx(successor), row["root"]] and not body,
                  "incorrect authorization")
        elif kind == PREPARED:
            check(indexed == [hx(tag), hx(word(day + 1)), row["root"]] and body == successor,
                  "incorrect preparation")
        else:
            check(indexed == [row["root"], hx(word(row["height"]))]
                  and body == raw(row["stateCommitment"]) + word(row["timeMs"]), "wrong publication")
    return votes


def duplicate(v, data, seat, charge):
    """The losing account repeats exactly the evidence it previewed."""
    tx = {"from": v.rpc("eth_accounts")[1 - seat], "to": SEE, "data": data, "gas": hex(RATE)}
    v.rpc("eth_call", tx, "latest", expected_error=SEQUENCE)
    if not charge:
        return None
    tid = v.rpc("eth_sendTransaction", tx)
    for _ in range(100):
        r = v.rpc("eth_getTransactionReceipt", tid)
        if r is not None:
            break
        sleep(0.05)
    check(r is not None, "duplicate receipt timeout")
    check(r["transactionHash"] == tid and r["status"] == "0x0"
          and r["from"] == tx["from"] and r["to"] == SEE and not r["logs"]
          and v.rpc("eth_getBlockByNumber", r["blockNumber"], False)["hash"] == r["blockHash"],
          "expected duplicate to revert")
    return tx_record(r, "duplicate", data)


def run(builder, old, epochs, artifacts, *, restart=None, charge=False):
    check(1 <= len(epochs) <= 18 and all(x < y for x, y in zip(epochs, epochs[1:])),
          "choose increasing epochs, preparing one handover per day")
    check(restart is None or 1 <= restart < len(epochs), "restart must follow a preparation")
    b = builder
    with chain() as rpc:
        v = Local(b, rpc, old, artifacts, recovery=True)
        tag, initial = origin(v)
        published = int.from_bytes(v.call("publishedThrough"), "big")
        staged = []
        duplicates = []
        for i, e in enumerate(epochs):
            staging = i < len(epochs) - 1
            started = perf_counter()
            data, height, row = from_archive(b, v, e, staging)
            build = elapsed(started)
            again = None
            if i == restart:
                started = perf_counter()
                b = Builder(builder.data, builder.material, slot_ms=builder.slot_ms)
                fresh = from_archive(b, v, e, staging)
                check(fresh == (data, height, row), "second relay rebuilt different evidence")
                again = elapsed(started)
                data, height, row = fresh
            seat = i % 2
            started = perf_counter()
            before, tx = send_update(rpc, data, seat)
            sent = elapsed(started)
            result = tx_record(tx, "prepare" if staging else "advance", data)
            votes = verify_logs(b, tx, b.records[e], staging, tag)
            tip = v.latest()
            if staging:
                check(not before and (tag, initial) == origin(v), "intermediate publication")
                day = row["day"] + 1
                check(progress(v, day) == (row["height"], raw(row["root"]), wire.state(row["state"])[12])
                      and v.call("authorized", day) == ZERO
                      and int.from_bytes(v.call("publishedThrough"), "big") == published,
                      "preparation changed published authority")
                staged.append(day)
            else:
                check(decode([v.output], before)[0] == tip and origin(v)[0] != tag, "wrong published state")
                check(tip[:10] == (raw(row["network"]), raw(row["root"]), raw(row["stateCommitment"]),
                                   e, row["slot"], row["height"], row["timeMs"], row["rule"],
                                   wire.state(row["state"])[-1], wire.state(row["state"])[11]),
                      "wrong endpoint")
                for day in staged:
                    check(v.call("authorized", day) == raw(b.lists[day]["root"])
                          and progress(v, day) == (0, ZERO, ZERO), "old progress still current")
            loss = duplicate(v, data, seat, charge)
            if loss:
                check(loss["calldata"] == result["calldata"], "different duplicate evidence")
                duplicates.append(loss)
            check(v.latest() == tip, "replay changed state")
            result.update(epoch=e, start=height, end=row["height"], accepted=tip[5], seat=seat,
                          buildMs=build, restartMs=again, sendMs=sent, root=row["root"],
                          weight=votes, duplicateRefused=True)
            v.receipts.append(result)
        deliveries = v.receipts[2:]
        return dict(source=b.profile["name"], slotMs=b.slot_ms, bootstrap=hx(v.pin), scope=hx(tag),
                    initial=initial[5], initialRoot=hx(initial[1]), end=tip[5], root=hx(tip[1]), state=hx(tip[2]),
                    daysPrepared=staged, publications=1, receipts=v.receipts, losses=duplicates,
                    gas=sum(r["gas"] for r in deliveries), bytes=sum(r["size"] for r in deliveries),
                    duplicateGas=sum(r["gas"] for r in duplicates), totalGas=sum(r["gas"] for r in v.receipts),
                    totalSize=sum(r["size"] for r in v.receipts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("openings", type=Path)
    parser.add_argument("anchor_height", type=int)
    parser.add_argument("epochs", nargs="+", type=int)
    parser.add_argument("--restart-after", type=int, help="rebuild the next proof with an empty local cache")
    parser.add_argument("--price-duplicates", action="store_true", help="mine losing attempts on local Anvil")
    parser.add_argument("--artifacts", type=Path, default=Path("work/foundry-out"))
    parser.add_argument("--slot-ms", choices=wire.SLOT_MS, default=wire.DEFAULT_SLOT_MS, type=int)
    a = parser.parse_args()
    b = Builder(a.export, a.openings, slot_ms=a.slot_ms)
    print(json.dumps(run(b, a.anchor_height, a.epochs, a.artifacts, restart=a.restart_after,
                         charge=a.price_duplicates), indent=2))


if __name__ == "__main__":
    main()
