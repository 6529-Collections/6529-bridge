"""Recheck a closed large roster with reusable key coordinates on a fresh Prague EVM."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.scale_fast import measure as fast_measure
from research.scale_points import measure as page_measure
from tools.r19 import scale_link as unit
from tools.r19 import scale_roster as roster
from tools.r19.compact import hx, read, tag
from tools.r19.sepolia import raw

from .build import FAST, POINTS, build

CREATION = {
    "PointFactory": "dd687d556e2e8df965e85fa75fea4e69a032586502610799acd5c1792293e286",
    "PageVote": "7164d3bf7603b961d6545c4cc72c4ebf4d63e4238a182bfed4d9638c29b4e249",
    "UnitRoster": "03b811d7bea78c3045d4667b14a9f23ceece9dfef821dcecb01aa536086d0bbf",
    "UnitLink": "f4439b85f7096ab1bf4f9039449974b76fb6f379330f198502cdc8d1b5838e37",
    "UnitOpenings": "3a7ca9c9a9d45a20b98ad4672d5a6e28b270aa44326b4d6b7b40baec9769488e",
    "StateFacts": "0ecbea5a1401137cd2dcc9c5e514cb383d64998362ba05b4ce530418c47d3ddd",
}


ACCELERATED = {
    "PointFactory": "3cfba28ef2d516ed1c42a05d6da34d550d1052e3913f51ced55f8370c194f3e5",
    "FastVote": "a30857caf4d9251f95acbbcfe1b86df3aab9fabda502dcbce6e46a438bac1f20",
    "UnitRoster": "e1ee1f295ef83b96db2a0ee7d9715a13ef66ac516499c437b0cd017194633749",
    "UnitLink": "a7d9b65e474650d7deede3eadcd1645b94eb07a03f2d6534bc686d6ffd548fcc",
    "UnitOpenings": CREATION["UnitOpenings"],
    "StateFacts": CREATION["StateFacts"],
}


def setup(lab, archive, fast=False):
    products = ACCELERATED if fast else CREATION
    measure = fast_measure if fast else page_measure
    domain, factory = ("UnitFastLink", FAST) if fast else ("UnitPageLink", POINTS)
    for name, digest in products.items():
        code = raw(unit.artifact(lab.out, name, name)["bytecode"]["object"])
        check(keccak(code).hex() == digest, "different build " + name)
    for name, expected in (("PointFactory", factory), ("UnitOpenings", unit.READER)):
        runtime, _ = lab.push(name, "constructor")
        check(keccak(runtime) == expected, "wrong factory or reader")
    lab.push(
        "UnitLink",
        "constructor",
        archive.start,
        lab.addresses["PointFactory"],
        lab.addresses["UnitOpenings"],
    )
    pin = tag(domain, unit.wire.pin(archive.start), factory, unit.READER)
    check(lab.call("UnitLink", "bootstrap") == pin, "wrong origin")
    check(
        lab.call("UnitLink", "latest") == unit.state_at(archive, 0, pin),
        "wrong genesis",
    )
    for name, getter in ((roster.NAME, "roster"), (measure.NAME, "votes")):
        lab.artifacts[name] = unit.artifact(lab.out, name, name)
        lab.addresses[name] = hx(lab.call("UnitLink", getter)[-20:])
    check(
        lab.call(measure.NAME, "roster") == lab.call("UnitLink", "roster"),
        "wrong roster",
    )
    return pin


def digest(rows):
    return sha256(
        json.dumps(
            [
                [
                    r[k]
                    for k in ("action", "seat", "calldata", "size", "gas", "accepted")
                ]
                for r in rows
            ],
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


def summary(results):
    rows = results["receipts"]
    groups = {}
    for r in rows:
        name, method = r["action"].split(".")
        if not r["accepted"]:
            k = "repeat"
        elif name == "StateFacts":
            k = "reader" if method == "constructor" else "query"
        elif method == "constructor":
            k = "deploy"
        elif name == "UnitRoster":
            k = "roster"
        elif name == "UnitLink":
            k = "publish"
        else:
            check(
                name in ("PageVote", "UnitVote", "FastVote"), "unexpected preparation"
            )
            k = "points" if method == "append" else "ballots"
        line = groups.setdefault(k, {"count": 0, "gas": 0, "bytes": 0, "peak": 0})
        line["count"] += 1
        line["gas"] += r["gas"]
        line["bytes"] += r["size"]
        line["peak"] = max(line["peak"], r["gas"])
    return {"digest": digest(rows), "groups": groups}


def run(root, out, reference, fast=False):
    measure = fast_measure if fast else page_measure
    b = unit.Archive(root)
    payload = encode([unit.LINK], [b.link()])
    with unit.chain() as rpc:
        lab = unit.Lab(rpc, out)
        pin = setup(lab, b, fast)
        roster.populate(lab, b.profile)
        measure.bind(lab, b.profile)
        for epoch in (7, 8):
            roster.prepare(lab, b.profile, epoch, b.mixes[epoch])
        counts = measure.verify(lab, b.profile, b.data)
        count = len(lab.receipts)
        measure.bind(lab, b.profile)
        check(
            counts == measure.verify(lab, b.profile, b.data)
            and count == len(lab.receipts),
            "cache miss",
        )
        check(
            lab.call("UnitLink", "latest") == unit.state_at(b, 0, pin),
            "early publication",
        )
        _, value = unit.deliver(lab, b, payload, pin)
        results = {
            "size": b.profile.size,
            "timely": b.row(71)["currTargetWeight"],
            "root": b.row(48)["root"],
            "pin": hx(pin),
            "claim": hx(value),
            "receipts": lab.receipts,
            "counts": {str(k): v for k, v in counts.items()},
        }
    check(
        all(
            reference[k] == results[k]
            for k in ("size", "timely", "root", "claim", "counts")
        ),
        "different precomputed archive or result",
    )
    check(results["pin"] != reference["pin"], "wrong origin separation")
    for action in ("UnitRoster.append", "UnitLink.advance", "StateFacts.value"):

        def inputs(report, key=action):
            return [
                (t["calldata"], t["accepted"])
                for t in report["receipts"]
                if t["action"] == key
            ]

        check(
            inputs(reference) and inputs(reference) == inputs(results),
            "different inputs for " + action,
        )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("original", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Use the size-aware draw and FastVote together",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", type=Path)
    group.add_argument("--out", type=Path)
    args = parser.parse_args()
    check(not args.output.exists(), "occupied report")
    out = build(args.build, args.fast) if args.build else args.out
    original = read(args.original)
    results = run(args.archive, out, original, args.fast)
    result = {"original": summary(original), "cached": summary(results)}
    with args.output.open("x", encoding="utf8") as f:
        json.dump(dict(results, comparison=result), f, sort_keys=True, indent=2)
    print(results["size"], result["cached"])


if __name__ == "__main__":
    main()
