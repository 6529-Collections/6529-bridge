"""Replay both readings of a frozen participation set on separate private chains."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage

from eth_abi import decode

from reader.codec import _unique, blob, check
from research.r20_list import projection
from research.r20_weights.replay import TABLE, _hex, _refuse, _runtime
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import Lab

from .build import HERE, build

# Day 20747. Only the epoch-39 votes already included at slot 319.
CASES = {
    1000: ("05-through-320", "ecf2ff83f6ecec3d721858055408689fd4105e76633388c528940ef2dd651c0f", 224152080),
    2000: ("06", "407261a04fbcde7811afd893d87b20afac08995e7b95d232d35ee5f849de4f8c", 859684509),
    4096: ("07", "ef1474c56dc8d75086af50c29e66c9b2c953bd5e6005b6351ba3aee8c6d44352", 3536549646),
}
USES = (1, 2, 4, 8, 24, 96, 360)
PIN = json.loads((HERE.parent / "r20_weights/reference.json").read_bytes())["sizes"]


def snapshot(archive, count):
    label, digest, expected = CASES[count]
    source = archive / ("seats-" + label)
    pair = projection(archive / ("seats-" + label[:2]), count)
    roster = pair.current
    data = (source / "suffix.json").read_bytes()
    check(sha256(data).hexdigest() == digest, "different frozen window")
    suffix = json.loads(data, object_pairs_hook=_unique)
    check(suffix["synthetic"] is True and (suffix["W"], suffix["X"], suffix["F"]) == (roster.w, roster.x, roster.f),
          "different trial")
    rows = [r for r in suffix["blocks"] if 313 <= r["slot"] <= 319]
    check([r["slot"] for r in rows] == list(range(313, 320)) and
          all(r["day"] == roster.day == 20747 and r["epoch"] == 39 and blob(r["roster"]) == roster.root
              for r in rows), "wrong comparison interval")
    votes = []
    for row in rows:
        for v in row["votes"]:
            check(v["slot"] == row["slot"] - 1 and blob(v["roster_root"]) == roster.root, "wrong duty")
            votes.append(v["index"])
    record = rows[-1]["masks"]["39"]
    mask = blob(record["bitmap"], (count + 7) // 8)
    indices = [i for i in range(count) if mask[i >> 3] >> (i & 7) & 1]
    check(len(indices) == 7*count//8 and indices == sorted(votes) == record["indices"]
          and blob(record["value"], 8 + len(mask)) == bytes.fromhex("0c190001") + len(mask).to_bytes(4, "big") + mask,
          "different participation bitmap")
    raw = roster.weights
    credit = sum(int.from_bytes(raw[i*9:i*9+8], "big") for i in indices if raw[i*9+8] == 2)
    check(credit == expected == rows[-1]["after"]["current_weight"], "different conditional credit")
    clears = 6 * credit > 2 * max(2 * roster.x, roster.w - roster.f)
    return pair, mask, dict(root=rows[-1]["root"], roster=_hex(roster.root), maskSha256=sha256(mask).hexdigest(),
                            suffixSha256=digest, count=count, positions=len(indices), credit=credit, clears=clears,
                            w=roster.w, x=roster.x, f=roster.f)


def price(item):
    return {"gas": item["gas"], "bytes": item["size"]}


def lane(out, pair, mask, evidence, cached):
    roster = pair.current
    n, day, rows = roster.count, roster.day, roster.weights
    pins = PIN[str(n)]
    with chain() as rpc:
        lab = Lab(rpc, out)
        lab.push("Projection", "constructor", n)
        for r in (pair.previous, roster):
            check(decode(TABLE, lab.call("Projection", "table", r.day)) ==
                  (r.keys_hash, r.weights_hash, r.count, r.w, r.x, r.f), "different day commitment")
        check(_hex(_runtime(lab, "Projection")) == pins["projection"], "different projection runtime")
        base = (lab.addresses["Projection"], blob(pins["bootstrap"]), blob(pins["projection"]))
        pages = (bytes(20), bytes(32))
        if cached:
            lab.push("R20Weights", "constructor", *base)
            pages = (lab.addresses["R20Weights"], _runtime(lab, "R20Weights"))
        lab.push("VoteOnly", "constructor", *base, *pages)
        setup = {i["action"]: price(i) for i in lab.receipts}
        runtime = {name: _hex(_runtime(lab, name)) for name in lab.addresses}
        method = "cached" if cached else "direct"
        args = (day, mask) if cached else (day, mask, rows)
        opening = {"gas": 0, "bytes": 0}
        if cached:
            _refuse(lab, "VoteOnly", "cached", args, "Unavailable()")
            for bad in (pair.previous.weights, rows[:-9]):
                _refuse(lab, "R20Weights", "open", (day, bad), "BadWeightTable()")
            lab.push("R20Weights", "open", day, rows, seat=2, preview=1)
            opening = price(lab.receipts[-1])
            check(decode(["bytes"], lab.call("R20Weights", "packed", day)) == (rows,), "wrong stored rows")
        else:
            _refuse(lab, "VoteOnly", "cached", (day, mask), "DifferentProgram()")
            for bad in (pair.previous.weights, rows[:-9]):
                _refuse(lab, "VoteOnly", "direct", (day, mask, bad), "DifferentTable()")
        _refuse(lab, "VoteOnly", method, (day, mask[:-1], *args[2:]), "InvalidMask()")
        check(decode(["uint64", "bool"], lab.call("VoteOnly", method, day, bytes(len(mask)), *args[2:]))
              == (0, False), "empty selection")
        for seat in (1, 2):
            answer, logs = lab.push("VoteOnly", method, *args, seat=seat, preview=3-seat)
            check(not logs and decode(["uint64", "bool"], answer) == (evidence["credit"], evidence["clears"]),
                  "different selection result")
        a, b = lab.receipts[-2:]
        check(price(a) == price(b) and a["calldata"] == b["calldata"], "different repeated receipt")
    return dict(setup=setup, runtime=runtime, opening=opening, selection=price(a)), lab.receipts


def comparison(direct, cached):
    # Count independent cold transactions of exactly this shape, excluding deployment.
    totals = {}
    for k in USES:
        totals[str(k)] = {
            name: {q: r["opening"][q] + k * r["selection"][q] for q in ("gas", "bytes")}
            for name, r in (("direct", direct), ("cached", cached))
        }
    difference = direct["selection"]["gas"] - cached["selection"]["gas"]
    check(difference > 0, "cache has no per-selection saving")
    return dict(firstGasSaving=cached["opening"]["gas"] // difference + 1, independent=totals)


def write(path, data):
    with path.open("xb") as target:
        target.write((json.dumps(data, sort_keys=True, indent=2) + "\n").encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    out = build(args.work)
    results = {}
    for n in CASES:
        check(disk_usage(args.work).free > 19 * 2**30, "insufficient reserve")
        pair, mask, evidence = snapshot(args.archive, n)
        direct, tx1 = lane(out, pair, mask, evidence, False)
        cached, tx2 = lane(out, pair, mask, evidence, True)
        results[str(n)] = dict(evidence=evidence, direct=direct, cached=cached, **comparison(direct, cached))
        write(args.work / f"receipts-{n}.json", dict(direct=tx1, cached=tx2))
        print(n, direct["selection"], cached["selection"], cached["opening"], results[str(n)]["firstGasSaving"],
              flush=True)
    write(args.work / "results.json", results)


if __name__ == "__main__":
    main()
