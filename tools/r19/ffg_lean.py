"""Prepare NativeFfg cases from validator 4a1921b4's Lean finality vectors.

Run python tools/r19/ffg_lean.py CHECKOUT to compare the saved fixture.
The adapter follows crates/chain-exec/tests/lean_finality.rs. The 13 totals
cases check its roster logic here. Solidity receives the 70 FFG cases,
including the ten runs with activity and first-day filtering already applied.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import encode

PIN = "9f873ce393d039fef89434893a442e7539583b095dcf76d7688a676b01ece1d1"
SOURCE = Path("crates/chain-exec/vectors/lean/finality.json")
FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/r19/native/lean-finality.abi"

POINT = "(uint64,bytes32)"
STATE = f"(uint8,{POINT},{POINT},{POINT},uint64,uint64,uint64)"
DAY = "(uint64,uint64,uint64,bool)"
VOTE = f"(uint64,uint64,{POINT},uint64)"
STEP = f"(uint64,uint16,bytes32,bytes32,{DAY},{DAY})"
TYPES = [
    "(uint64,uint64,uint64,bool)[]",
    f"({STATE},{VOTE},uint8,{STATE})[]",
    "(uint64,uint64,uint64,uint64,uint64[])[]",
    f"(string,{STATE},{STEP},{STATE},bytes,bytes)[]",
    f"(string,({VOTE}[],{STEP})[],{STATE},bytes)[]",
]


def check(ok, label):
    if not ok:
        raise ValueError(label)


def point(p):
    return p["epoch"], bytes.fromhex(p["root"][2:])


def state(s):
    return (s["bits"], point(s["prevJustified"]), point(s["currJustified"]), point(s["finalized"]),
            s["prevTargetWeight"], s["currTargetWeight"], s["oldestEpoch"])


def vote(op, weight):
    return op["blockEpoch"], op["voteEpoch"], point(op["source"]), weight


def justifications(want):
    return b"".join(j["epoch"].to_bytes(8, "big") + j["weight"].to_bytes(8, "big") for j in want["justified"])


def day_of(clock, e):
    return clock["day0"] + e * clock["slotsPerEpoch"] // clock["slotsPerDay"]


def step(config, op, days):
    e = op["c"] - 1
    epochs = (max(e - 1, 0), e)
    roots = dict(map(point, op["checkpoints"]))
    return (op["c"], config["rules"]["voteInclusionEpochs"],
            *(roots.get(t, bytes(32)) for t in epochs),
            *(days.get(day_of(config["clock"], t), (0, 0, 0, False)) for t in epochs))


def roster(entries, fix, window):
    """Return raw W, X, F and the active flags in input order."""
    active = [not first and last > 0 and last + window >= fix for _, last, first in entries]
    w = sum(weight for weight, _, _ in entries)
    x = sum(row[0] for row, yes in zip(entries, active) if yes)
    f = sum(weight for weight, _, first in entries if first)
    return (w, x, f, True), active


def run(case):
    clock, want = case["clock"], case["expect"]
    start, first_day = clock["t0"], clock["day0"]
    last = {g["account"]: start for g in case["genesis"]}
    total = sum(g["weight"] for g in case["genesis"])
    days = {first_day: (total, total, 0, True)}
    flags = {first_day: dict.fromkeys(last, True)}
    rounds, votes = [], []
    for op in case["ops"]:
        kind = op["op"]
        if kind in ("vote", "auth"):
            a = op["account"]
            last[a] = max(last.get(a, 0), op.get("t", 0))
        elif kind == "fix":
            d = op["day"]
            if not op["entries"]:
                days[d], flags[d] = days[d - 1], flags[d - 1]
                continue
            accounts = {v["account"]: v["weight"] for v in op["entries"]}
            prior = flags.get(d - 1, {})
            rows = [(weight, last.get(a, 0), a not in prior) for a, weight in accounts.items()]
            days[d], active = roster(rows, op["fixMs"], case["rules"]["activeWindowMs"])
            flags[d] = dict(zip(accounts, active))
        elif kind == "count":
            active = flags.get(day_of(clock, op["voteEpoch"]), {})
            weight = sum(v["weight"] for v in op["votes"] if active.get(v["account"]))
            if weight:
                votes.append(vote(op, weight))
        elif kind == "epoch":
            rounds.append((votes, step(case, op, days)))
            votes = []
        else:
            raise ValueError(kind)
    check(not votes, case["id"])
    for item in want["rosters"]:
        w, x, f, _ = days[item["day"]]
        check((w - f, x) == (item["W"], item["X"]), case["id"])
    for item in want["lastVoteMs"]:
        check(last.get(item["account"], 0) == item["ms"], case["id"])
    return case["id"], rounds, state(want["finality"]), justifications(want)


def fixture(source):
    check(sha256(source).hexdigest() == PIN, "wrong Lean finality SHA-256")
    v = json.loads(source)
    check((v["format"], v["machine"], v["version"]) == ("6529-sm-vectors/1", "finality", 4), "wrong format")
    thresholds, counts, checkpoints, epochs, runs = [], [], [], [], []
    totals = 0
    for case in v["cases"]:
        name, want = case["id"], case["expect"]
        i = case.get("input", case)
        if "rules" in i:
            keys = ("finalityNum", "finalityDen", "floorNum", "floorDen")
            check(tuple(i["rules"][key] for key in keys) == (2, 3, 1, 2), name)
        kind = case.get("fn", case["kind"])
        if kind == "justified":
            thresholds.append((i["W"], i["X"], i["weight"], want))
        elif kind == "count":
            target = ("none", "previous", "current").index(want["kind"])
            counts.append((state(i["finality"]), vote(i, i["weight"]), target, state(want["finality"])))
        elif kind == "checkpoints":
            checkpoints.append((i["slotsPerEpoch"], i["parentSlot"], i["slot"], i["floor"], want))
        elif kind == "epoch":
            # Lean W already excludes first-day weight. Keep missing days absent.
            days = {d["day"]: (d["W"], d["X"], 0, True) for d in i["rosters"]}
            epochs.append((name, state(i["before"]), step(i, i, days), state(want["after"]),
                           justifications(want), bytes(want["rules"])))
        elif kind == "totals":
            rows = [(a["weight"], a["lastVoteMs"], a["firstDay"]) for a in i["entries"]]
            (w, x, f, _), active = roster(rows, i["fixMs"], i["activeWindowMs"])
            check((w - f, x, active) == (want["W"], want["X"], want["active"]), name)
            totals += 1
        elif kind == "run":
            runs.append(run(case))
        else:
            raise ValueError(kind)
    groups = [thresholds, counts, checkpoints, epochs, runs]
    check([len(group) for group in groups] + [totals] == [33, 8, 7, 12, 10, 13], "wrong coverage")
    return encode(TYPES, groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--create", action="store_true", help="write the fixture only if absent")
    args = parser.parse_args()
    body = fixture((args.checkout / SOURCE).read_bytes())
    if args.create:
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        with FIXTURE.open("xb") as out:
            out.write(body)
    check(FIXTURE.read_bytes() == body, "Lean fixture differs")
    print("13 Python roster checks, 70 Solidity inputs", len(body), sha256(body).hexdigest())
