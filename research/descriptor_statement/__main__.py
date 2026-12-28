"""Build an EVM request for the standalone exact-descriptor proof checker."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.descriptor_keys.install import install_roles
from research.seats_delivery.__main__ import changed, event, replace
from research.shs_quorum.rehearse import transcript
from research.shs_quorum.report import totals
from research.thousand_delivery.profiles import Trial
from tools.r19.annual_cost_local import artifact
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab, tagged

from .expected import PINS, compressed, inspect_work, load_reference
from .grant import GRANTS, grant_profile

PENDING = hx(keccak(b"Pending(bytes32,uint64,bytes32)"))
REQUESTED = hx(keccak(b"Requested(bytes32,bytes32)"))

INDEXED = "730f4dd8e82ead6838b90506b7dc6d3e3ef56c4c02686b6d5c0fbd20be2baaa7"
VARIANTS = {
    "indexed": {
        "DescriptorRequest": INDEXED,
        "DescriptorKeys": "57f4b655a26c7877f25237392c1094ae67736f7da14c57cbd5d05c52eb74003b",
    },
    "fast": {
        "DescriptorRequest": INDEXED,
        "DescriptorKeys": "ef30b09f64db8bc65afe054af51549f13df96b4cd7ffecb57a40456fa39b57d3",
    },
    "grant": {
        "GrantRequest": "5322353f8164300e14ad5207d20c44461ee18649cc865322b93240732346acf8",
        "GrantKeys": "ebca4217afa2664821913241f89f252c3fc04a67b27abc43f8956dd56a9f626c",
    },
}
ROLE = {
    1000: "59e3e1bce35804c8c3107f342c3070b78201248eb4bb15ba7774e02129e57e42",
    2000: "6b1cbebcb15f3339c78025a7482c3167b26d186063300219f94299b640a5c56a",
    4096: "8ce56fd9665152cde917779ea8229dc165a69dd7a8474d98fdb3862cb43bfbc6",
}
OPEN = {
    1000: "71a882a1fb789aa050aae12ec5ead69e16846498d489f42a27100e23995fb2d4",
    2000: "9380ad7e02c523692d8fc09aeaf16a70fb15636ce587e494361e3743b620db3c",
    4096: "e53f91bac6fa427336852423c71d9dc0f1b30bbc879a40967df5d5b147d4db05",
}


def deploy(lab, args, source, trial):
    old = trial.prefix(lab, args.archive, args.companion)
    end_old = len(lab.receipts)
    check(old["head"] == source["roots"][287], "different predecessor")
    lab.out = args.roles
    app, keys = VARIANTS[args.mode]
    manifest = install_roles(lab, args.archive, trial.seats)
    check(manifest == source["manifest"], "different role enrollment")
    end_enrollment = len(lab.receipts)
    if args.mode != "indexed":
        lab.out = args.consumer
    lab.push(keys, "constructor", lab.addresses[trial.duties], trial.seats)
    check(
        lab.call(keys, "count") == trial.seats.to_bytes(32, "big")
        and raw(lab.addresses[trial.duties]) == lab.call(keys, "duties")[-20:],
        "wrong installed roles",
    )
    label = "ThousandOpenings" if trial.seats == 1000 else "ManyOpenings"
    # Forge omits an implicit no-argument constructor in the ABI.
    # Use the exact original creation bytecode and local ABI metadata.
    product = artifact(args.openings, label, label)
    check(
        not any(entry["type"] == "constructor" for entry in product["abi"]),
        "explicit constructor",
    )
    product["abi"].append({"type": "constructor", "inputs": []})
    lab.out = args.work / "implicit"
    dest = lab.out / (label + ".sol")
    dest.mkdir(parents=True)
    (dest / (label + ".json")).write_text(
        json.dumps(
            {
                "abi": product["abi"],
                "bytecode": {"object": product["bytecode"]["object"]},
            }
        )
    )
    lab.push(label, "constructor")
    names = ["BlsWindow", trial.duties, keys, label]
    hashes = [
        keccak(raw(lab.rpc("eth_getCode", lab.addresses[n], "latest"))) for n in names
    ]
    pin = tagged(
        "6529.DescriptorRequest.v1",
        ["bytes32", "bytes32", "uint32"] + ["bytes32"] * 4,
        [old["plan"], source["manifest"], trial.seats, *hashes],
    )
    lab.out = args.consumer
    lab.push(app, "constructor", lab.addresses[keys], lab.addresses[label], pin)
    check(
        lab.call(app, "bootstrap") == pin
        and lab.call(app, "anchor") == source["roots"][264],
        "not pinned",
    )
    expected = {
        **VARIANTS[args.mode],
        label: OPEN[trial.seats],
        trial.duties: ROLE[trial.seats],
    }
    for name, digest in expected.items():
        check(
            keccak(raw(lab.artifacts[name]["bytecode"]["object"])).hex() == digest,
            "different bytecode: " + name,
        )
    return end_old, end_enrollment, hx(pin)


def check_event(logs, address, slot, work, source, digest):
    key = hx(keccak(work))
    check(len(logs) == 1 + int(slot == 320), "events")
    event(
        logs[0],
        address,
        [PENDING, key],
        encode(["uint64", "bytes32"], [slot, source["roots"][slot]]),
    )
    if slot == 320:
        event(logs[1], address, [REQUESTED, hx(digest), key], b"")


def trial_run(args):
    trial = Trial(args.seats)
    source = trial.package(args.archive)
    doc, rows = load_reference(args.seats, args.expected)
    frames = compressed(source, doc)
    app, _ = VARIANTS[args.mode]
    check((args.mode == "grant") == bool(args.grant), "different guest profile")
    if args.grant:
        original = doc
        doc, rows = grant_profile(args.grant, trial.seats, source, rows)
        check(
            doc["config"] == original["config"] and doc["grant"] == original["grant"],
            "different native registration",
        )
    args.work.mkdir(parents=True)
    with chain() as rpc:
        lab = Lab(rpc, args.prefix)
        end_old, end_roles, pin = deploy(lab, args, source, trial)
        setup = len(lab.receipts)
        addr = lab.addresses[app]

        def refuse(reason, method, *params):
            before = rpc("eth_getProof", addr, [], "latest")["storageHash"]
            _, logs = lab.push(app, method, *params, seat=2, refused=reason)
            check(
                not logs
                and before == rpc("eth_getProof", addr, [], "latest")["storageHash"],
                "refusal state",
            )

        first = 2 if args.swap else 1
        ans, logs = lab.push(
            app, "begin", source["meta"], seat=first, preview=3 - first
        )
        (work,) = decode(["bytes"], ans)
        check_event(logs, addr, 311, work, source, bytes(32))
        inspect_work(work, source, rows, 311)
        if args.controls:
            refuse("BadSequence()", "begin", source["meta"])
            refuse("BadSequence()", "extend", changed(work), frames[:1])
            refuse("BadSequence()", "extend", work, [])
            refuse("BadSequence()", "extend", work, frames[1:2])
            refuse("BadReveal()", "extend", work, [replace(frames[0], 2, bytes(32))])
            refuse(
                "WrongGroup()",
                "extend",
                work,
                [replace(frames[0], 5, frames[0][5][1:])],
            )
            refuse("WrongGroup()", "extend", work, [replace(frames[0], 3, bytes(32))])
        for i in range(0, 9, args.batch):
            group = frames[i : i + args.batch]
            # A fresh sender takes the first group even when all nine fit.
            seat = 1 + (first + i // args.batch) % 2
            slot = 311 + i + len(group)
            if slot == 320:
                # A detached proposal hash is an input to proof verification.
                # It is not independently authenticated by this calculator.
                other = [*group[:-1], replace(group[-1], 4, changed(group[-1][4]))]
                _, wrong = decode(
                    ["bytes", "bytes32"], lab.call(app, "extend", work, other)
                )
                check(
                    wrong != raw(doc["public32"]) and wrong != bytes(32),
                    "proposal digest ignored",
                )
                (args.work / "other.bin").write_bytes(wrong)
            before = work
            ans, logs = lab.push(
                app, "extend", work, group, seat=seat, preview=3 - seat
            )
            work, digest = decode(["bytes", "bytes32"], ans)
            check_event(logs, addr, slot, work, source, digest)
            w = inspect_work(work, source, rows, slot)
            check(
                digest == (raw(doc["public32"]) if slot == 320 else bytes(32)),
                "different statement",
            )
            if args.controls and slot == 320:
                refuse("BadSequence()", "extend", before, group)
                refuse("BadSequence()", "extend", work, frames[-1:])
        (args.work / "input.bin").write_bytes(digest)
        receipts = lab.receipts
        submitted = [r for r in receipts[setup:] if r["accepted"]]
        failed = [r for r in receipts[setup:] if not r["accepted"]]
        check(
            len(submitted) == 1 + (9 + args.batch - 1) // args.batch
            and len(failed) == (9 if args.controls else 0),
            "coverage",
        )
        check(len({r["sender"] for r in submitted}) == 2, "need both senders")
        check(
            all(int(r["gas"]) < 16_000_000 and r["size"] <= 125000 for r in receipts),
            "oversized",
        )
        result = {
            "seats": args.seats,
            "batch": args.batch,
            "expectedSha256": PINS[args.seats],
            "mode": args.mode,
            "grantSha256": GRANTS[args.seats] if args.grant else None,
            "scheduledDuties": sum(r[1] + 1 for r in rows),
            "bootstrap": pin,
            "public32": hx(digest),
            "unverifiedOther": hx(wrong),
            "selected": hx(w[0][1]),
            "state": hx(w[0][2]),
            "target": hx(w[5]),
            "support": w[10],
            "endorsing": w[11],
            "proofVerifiedOnChain": False,
            "callsSha256": transcript(lab, args.work),
            "costs": {
                "predecessor": totals(receipts[:end_old]),
                "enrollment": totals(receipts[end_old:end_roles]),
                "setup": totals(receipts[end_roles:setup]),
                "request": totals(submitted),
                "refusals": totals(failed),
                "peakRequestGas": max(r["gas"] for r in submitted),
            },
            "addresses": lab.addresses,
            "receipts": receipts,
        }
        check(
            sha256((args.work / "calls.jsonl").read_bytes()).hexdigest()
            == result["callsSha256"],
            "call log",
        )
        (args.work / "report.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8"
        )
        print("requested", hx(digest), result["costs"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in (
        "archive",
        "prefix",
        "companion",
        "roles",
        "openings",
        "consumer",
        "expected",
        "work",
    ):
        p.add_argument(name, type=Path)
    p.add_argument("--seats", type=int, required=True, choices=tuple(PINS))
    p.add_argument("--batch", type=int, default=1, choices=range(1, 10))
    p.add_argument("--controls", action="store_true")
    p.add_argument("--swap", action="store_true")
    p.add_argument("--mode", choices=tuple(VARIANTS), default="indexed")
    p.add_argument("--grant", type=Path)
    trial_run(p.parse_args())
