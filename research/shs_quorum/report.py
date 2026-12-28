"""Reconcile the two private 02b receipt series. This never authenticates consensus."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.link_packing.packet import unpack
from research.quorum_prover.fixture import registered, sample
from tools.r19.daily_cost import hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import NIC, STATE
from tools.r19.shs_links import LINK

from .prover import PROFILES
from .rehearse import EXPECTED, PROVEN, READ, STATE_ROOT, E, test_case

DELIVER = keccak(b"deliver(bytes,bytes,int128,uint64)")[:4]
ARGS = ["bytes", "bytes", "int128", "uint64"]
RUNTIMES = {
    "tiny": "7a6680374afe150b5b2ef9bb2916b1bfaa9e298ef29846d3169de50b8c3df320",
    "test": "3c9c0b1cfe1247f682170a2cffda6b58ba67618a18969eb3b5270c3d9207d416",
}


def arithmetic(words, seats):
    """Check the fixture's active, non-first day profile with integer arithmetic."""
    check(seats in (5, 6) and len(words) == 17, "unexpected profile")
    check(all(type(w) is int and 0 <= w < 2**32 for w in words), "word range")
    check(all(words[:seats]) and not any(words[seats:6]), "active weights")
    masks = words[9:13]
    check(all(m < 1 << seats for m in masks), "mask outside active roster")
    check(not (masks[2] & masks[3]) and masks[3].bit_count() <= 1, "carry")
    check(sample(words[:6], *masks) == words, "tally mismatch")
    check(all(3 * n > 2 * words[6] for n in words[13:16]), "insufficient weight")


def totals(rows):
    return {
        "calls": len(rows),
        "gas": sum(x["gas"] for x in rows),
        "inputBytes": sum(x["size"] for x in rows),
    }


def reconcile(row, tx, index):
    check(
        row["number"] == tx["index"] == index and row["action"] == tx["action"],
        "ordering",
    )
    check(tx["chainId"] == "0x7a69" and int(tx["value"], 16) == 0, "laboratory only")
    check(row["sender"] == tx["from"] and row["contract"] == tx["created"], "identity")
    check(row["gas"] == tx["gasUsed"] and 0 < row["gas"] <= int(tx["gas"], 16), "gas")
    check(row["accepted"] is tx["success"] and type(tx["success"]) is bool, "status")
    data = raw(tx["input"])
    check(
        hx(keccak(data)) == row["calldata"]
        and len(data) == row["size"]
        and len(data) - data.count(0) == row["nonzero"],
        "input",
    )
    if "events" in row:
        check(
            row["recipient"] == tx["to"]
            and sha256(data).hexdigest() == row["calldataSha256"],
            "recipient or payload",
        )
        logs = [
            (v["address"], [raw(t) for t in v["topics"]], raw(v["data"]))
            for v in row["events"]
        ]
        check(
            tx["logHash"]
            == hx(keccak(encode(["(address,bytes32[],bytes)[]"], [logs]))),
            "receipt logs",
        )
        check(bool(logs) == row["accepted"], "unexpected application logs")


def application(data, packed, proved):
    check(data[:4] == DELIVER, "delivery method")
    parts = decode(ARGS, data[4:])
    check(data[4:] == encode(ARGS, parts) and parts[2:] == (36, 1), "NIC delivery")
    packet, claim = parts[:2]
    proof = b""
    if packed:
        packet, claim = unpack(parts[0])
        proof = parts[1]
    elif proved:
        check(packet[:32] == (64).to_bytes(32, "big"), "expected a link and a proof")
        link, proof = decode([LINK, "bytes"], parts[0])
        check(encode([LINK, "bytes"], [link, proof]) == packet, "pair encoding")
        packet = encode([LINK], [link])
    check(bool(proof) == proved, "proof mode")
    return packet, claim, proof


def report(folder):
    r = json.loads((folder / "result.json").read_bytes())
    blob = (folder / "calls.jsonl").read_bytes()
    check(
        r["chainId"] == 31337 and sha256(blob).hexdigest() == r["callsSha256"],
        "transcript",
    )
    calls = [json.loads(line) for line in blob.splitlines()]
    rows = r["receipts"]
    for i, (receipt, tx) in enumerate(zip(rows, calls, strict=True), 1):
        reconcile(receipt, tx, i)
    meta = r["profile"]
    name = meta["profile"]
    packed = r["packed"]
    check(type(packed) is bool and meta["runtimeKeccak"] == RUNTIMES[name], "program")
    words = registered()
    arithmetic(words, 6)
    check(meta["words"] == words, "public input")
    d, p = (32, 37) if packed else (31, 35)
    check(
        r["atSetup"] == {"shared": 28, "direct": d, "proved": p}
        and all(x["accepted"] for x in rows[:p]),
        "enrollment and deployment",
    )
    direct, proved, duplicate = rows[p], rows[-2], rows[-1]
    check(
        len(rows) >= p + 3
        and direct == r["direct"]
        and proved == r["proved"]
        and direct["accepted"]
        and proved["accepted"]
        and direct["sender"] != proved["sender"],
        "route comparison",
    )
    check(
        duplicate["action"] == "duplicate"
        and duplicate["calldata"] == proved["calldata"]
        and duplicate["recipient"] == proved["recipient"]
        and duplicate["sender"] != proved["sender"]
        and not duplicate["accepted"]
        and all(not x["accepted"] for x in rows[p + 1 : -2]),
        "controls or replay",
    )
    base, nic, _ = application(raw(calls[p]["input"]), packed, False)
    link, other, proof = application(raw(calls[-2]["input"]), packed, True)
    check(base == link == test_case()[0] and nic == other, "different source evidence")
    check(
        (keccak(proof).hex(), len(proof))
        == PROFILES[name][2:]
        == (meta["proofKeccak"], meta["proofBytes"]),
        "proof identity",
    )
    events = proved["events"]
    check(
        events[0]["topics"]
        == [PROVEN, "0x" + RUNTIMES[name], hx(keccak(encode(["uint256[]"], [words])))]
        and events[0]["data"] == hx(keccak(proof)),
        "statement",
    )
    check(
        len(events) == 4
        and all(
            a["topics"] == b["topics"] and a["data"] == b["data"]
            for a, b in zip(events[1:], direct["events"], strict=True)
        ),
        "route outputs",
    )
    check(
        events[-1]["topics"] == [READ, hx(E), hx(NIC[3:35])]
        and events[-1]["data"] == hx(EXPECTED[32:]),
        "historical NIC",
    )
    (state,) = decode([STATE], raw(r["latest"]))
    check(state[1:6] == (E, STATE_ROOT, 37, 296, 296), "published state")
    return {
        "profile": name,
        "packed": packed,
        "shared": totals(rows[:28]),
        "directSetup": totals(rows[28:d]),
        "proofSetup": totals(rows[d:p]),
        "direct": totals([direct]),
        "proved": totals([proved]),
        "directTotal": totals(rows[:d] + [direct]),
        "proofTotal": totals(rows[:28] + rows[d:p] + [proved]),
        "controls": totals(rows[p + 1 : -2]),
        "replay": totals([duplicate]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+")
    print(json.dumps([report(f) for f in parser.parse_args().runs], indent=2))
