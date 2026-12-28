"""Measure native list openings and committee cuts using disposable synthetic inputs."""

import argparse
import json
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median

from eth_abi import encode
from eth_hash.auto import keccak

from checked_schedule.run_native_history import VALIDATOR, build
from reader.codec import check

from .annual_cost import AGE_MS
from .certified_standing import FEED
from .daily_cost import chain, hx, send
from .native_relay import ENTRY
from .native_relay import entries as native_entries
from .native_relay import state as native_state
from .sepolia import ROOT, calldata, raw

NAME = "annual_cost_roster"
SOURCE = ROOT / "checked_schedule" / f"{NAME}.rs"
MANIFEST = f"""[package]
name = "{NAME}"
version = "0.0.0"
edition = "2021"
publish = false

[dependencies]
blst = {{ version = "=0.3.17", features = ["portable"] }}
chain-exec = {{ path = "../chain-exec" }}
chain-tx = {{ path = "../chain-tx" }}
serde_json = "=1.0.157"
"""
LOCK = f"""
[[package]]
name = "{NAME}"
version = "0.0.0"
dependencies = [
 "blst",
 "chain-exec",
 "chain-tx",
 "serde_json",
]
"""


def install(client):
    package = client / "crates" / NAME
    (package / "src").mkdir(parents=True)
    source = SOURCE.read_bytes()
    (package / "Cargo.toml").write_bytes(MANIFEST.encode())
    (package / "src/main.rs").write_bytes(source)
    with (client / "Cargo.lock").open("ab") as file:
        file.write(LOCK.encode())
    return NAME, NAME, sha256(MANIFEST.encode() + source + LOCK.encode()).hexdigest()


def capacity(n):
    """Preserve ABI width even for stress scenarios outside the protocol."""
    size = 100 + 480 * n
    return {"keys": n, "abi_bytes": size, "zero_only_floor": 21_000 + 10 * size}


def opening(day, entries):
    prefix = keccak(f"openRoster(uint32,{ENTRY}[])".encode())[:4]
    data = prefix + encode(["uint32", ENTRY + "[]"], [day, entries])
    row = capacity(len(entries))
    check(len(data) == row["abi_bytes"], "unexpected list ABI")
    nonzero = len(data) - data.count(0)
    row.update(nonzero=nonzero, prague_floor=row["zero_only_floor"] + 30 * nonzero)
    return row


def harness_receipt(contract, day, root, entries):
    """Check native outputs with a fresh, empty RosterHarness each time."""
    w = sum(e[6] for e in entries)
    x = sum(e[6] for e in entries if e[1])
    f = sum(e[6] for e in entries if e[2])
    with chain() as rpc:
        send(rpc, "harness", contract["bytecode"]["object"], FEED)
        data = calldata(contract, "open", day, raw(root), entries)
        receipt = send(rpc, "install", data)
        call = {"to": hx(FEED), "data": calldata(contract, "check", raw(root), w, x, f)}
        check(rpc("eth_call", call, "latest") == "0x", "wrong installed roster")
        check(receipt["size"] == capacity(len(entries))["abi_bytes"] + 32, "wrong harness size")
        return {"gas": receipt["gas"], "calldata": receipt["size"], "w": w, "x": x, "f": f}


def trial(row, contract):
    n = row["n"]
    entries = [(raw(a), True, False, raw(i), raw(p), raw(u), 1000) for a, i, p, u in row["points"]]
    check(
        len(entries) == n and (row["w"], row["x"], row["f"]) == (n * 1000, n * 1000, 0), "bad native counts"
    )
    summary = opening(row["day"], entries)
    summary.update(
        per_slot=row["per_slot"],
        max_members=row["max_members"],
        max_slot_members=row["max_slot_members"],
        samples=row["samples"],
    )
    for key in ("base_ns", "weight_ns", "membership_ns", "draw_ns"):
        values = [s[key] for s in row["samples"]]
        summary[key] = {"median": median(values), "maximum": max(values)}
    if n <= 32:
        weighted = [(*e[:6], 1001 + i % 101) for i, e in enumerate(entries)]
        extra = row["replacement"]
        newest = (
            raw(extra["account"]),
            False,
            True,
            raw(extra["id"]),
            raw(extra["public"]),
            raw(extra["point"]),
            1000,
        )
        changed = sorted([*entries[1:], newest], key=lambda e: e[3])
        summary["harness"] = {
            "base": harness_receipt(contract, row["day"], row["root"], entries),
            "weight": harness_receipt(contract, row["day"] + 1, row["weights_root"], weighted),
            "membership": harness_receipt(contract, row["day"] + 1, row["replacement_root"], changed),
        }
    return summary


def run(validator, work, directory):
    contract = json.loads((directory / "NativeRoster.t.sol/RosterHarness.json").read_bytes())
    exe, source = build(validator.resolve(strict=True), work.resolve(), install)
    result = subprocess.run([exe], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True)
    rows = [trial(json.loads(line), contract) for line in result.stdout.splitlines()]
    check(
        [r["keys"] for r in rows] == [5, 6, 16, 32, 64, 128, 512, 1000, 1024, 1601, 2000, 4096, 13796],
        "missing size",
    )
    return {
        "validator": VALIDATOR,
        "source_sha256": source,
        "binary_sha256": sha256(exe.read_bytes()).hexdigest(),
        "harness_sha256": sha256(raw(contract["bytecode"]["object"])).hexdigest(),
        "native": rows,
        "outside_protocol": [capacity(n) for n in (65536, 100000)],
    }


def retained(source, directory):
    """Compare native export times and list installation costs. No continuity claim."""
    contract = json.loads((directory / "NativeRoster.t.sol/RosterHarness.json").read_bytes())

    def load(name):
        return json.loads((source / f"{name}.json").read_bytes())

    summary = load("summary")
    lists = load("rosters")
    rosters = {r["day"]: r for r in lists}
    check(lists and len(rosters) == len(lists), "empty or repeated roster")
    records = [json.loads(line) for line in (source / "records.jsonl").read_bytes().splitlines()]
    check(records and len(records) == summary["observedRecords"], "incomplete export")
    check(records[-1]["root"] == summary["finalizedRoot"], "different final root")
    lag = Counter()
    announcements = {}
    for row in records:
        check(all(type(row[k]) is int and row[k] > 0 for k in ("height", "seenAtHeight")), "bad heights")
        target, observer = load(row["height"]), load(row["seenAtHeight"])
        check(target["root"] == row["root"] == observer["finalizedRoot"], "different record")
        check(
            (target["height"], observer["height"]) == (row["height"], row["seenAtHeight"]),
            "different heights",
        )
        check((target["slot"], observer["slot"]) == (row["slot"], row["seenAtSlot"]), "different slots")
        delay = observer["timeMs"] - target["timeMs"]
        check(delay >= 0 and delay == (observer["slot"] - target["slot"]) * 300000, "wrong clock")
        lag[delay] += 1
        fields = native_state(target["state"])
        check(fields[2:4] == (target["height"], target["timeMs"]), "different checkpoint metadata")
        day = target["day"]
        check(hx(fields[11]) == rosters[day]["root"], "different native roster")
        if fields[13] and day + 1 in rosters:
            check(hx(fields[12]) == rosters[day + 1]["root"], "different next roster")
            announcements.setdefault(
                day + 1,
                {"fixed_checkpoint": target["slot"], "seen": observer["slot"], "activation": fields[13]},
            )

    runs = []
    previous = {}
    for day, row in sorted(rosters.items()):
        members = {e["keyId"]: e for e in row["entries"]}
        common = previous.keys() & members.keys()
        check(len(members) == len(row["entries"]) <= 32, "unexpected list")
        receipt = harness_receipt(contract, day, row["root"], native_entries(row))
        check(all(receipt[k] == row[k] for k in ("w", "x", "f")), "different native totals")
        runs.append(
            {
                "day": day,
                "keys": len(members),
                "removed": len(previous.keys() - members.keys()),
                "reweighted": sum(previous[k]["weight"] != members[k]["weight"] for k in common),
                "changed_activity": sum(previous[k]["active"] != members[k]["active"] for k in common),
                "announcement": announcements.get(day),
                "harness": receipt,
            }
        )
        previous = members
    return {
        "scope": "Supplied roots and native export only. The harness cannot authenticate earlier lists.",
        "record_sha256": summary["recordSha256"],
        "records": len(records),
        "delay_ms": lag,
        "over_payment_age": sum(v for k, v in lag.items() if k > AGE_MS),
        "lists": runs,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, nargs="?")
    parser.add_argument("work", type=Path, nargs="?")
    parser.add_argument("--retained", type=Path, help="Measure an existing offline native evidence export")
    parser.add_argument("--artifacts", type=Path, default=ROOT / "work/foundry-out")
    args = parser.parse_args()
    if args.retained and not (args.validator or args.work):
        result = retained(args.retained, args.artifacts)
    elif args.validator and args.work and not args.retained:
        result = run(args.validator, args.work, args.artifacts)
    else:
        parser.error("supply either VALIDATOR WORK or --retained EXPORT")
    print(json.dumps(result, indent=2))
