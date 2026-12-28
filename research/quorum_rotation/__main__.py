"""Replay the registered Trial 03 twice on isolated zero-value Prague chains."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.quorum_prover.rotation import DIGESTS, windows
from tools.r19 import rotation_cost as r
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw

from .build import PROGRAM, SHA

LINK = r.LINK
PROVEN = hx(keccak(b"Proven(bytes32,bytes32)"))


def statement(words):
    return keccak(encode(["uint256[]"], [words]))


def load_proofs(folder):
    proofs = {}
    for h, words in windows().items():
        path = folder / str(h)
        proof = raw((path / "app.wire.hex").read_text().strip())
        meta = json.loads((path / "app.meta.json").read_bytes())
        check(
            sha256(proof).hexdigest() == DIGESTS[h]
            and meta["public_values"] == words
            and meta["field"] == "gl3"
            and meta["log_trace"] == 6
            and meta["num_queries"] == 21
            and meta["query_pow_bits"] == 20,
            "different proof or public statement",
        )
        proofs[h] = proof, words
    return proofs


def stage(lab, h, proofs):
    proof, words = proofs[h]
    key = statement(words)
    seat = 1 if h in (552, 584) else 2
    before = lab.call(LINK, "latest")
    check(not lab.number(LINK, "proven", key), "premature proof")
    lab.stage = f"prove{h}"
    reply, logs = lab.push(LINK, "prove", proof, words, seat=seat, preview=3 - seat)
    receipt = lab.receipts[-1]
    check(
        not reply
        and len(logs) == 1
        and logs[0]["address"] == lab.addresses[LINK]
        and logs[0]["topics"] == [PROVEN, hx(key), hx(keccak(proof))]
        and logs[0]["data"] == "0x"
        and logs[0]["transactionHash"] == receipt["tx"]
        and logs[0]["blockHash"] == receipt["block"]
        and not logs[0]["removed"]
        and lab.number(LINK, "proven", key) == 1,
        "wrong proof event",
    )
    receipt.update(
        proofFor=h,
        statement=hx(key),
        words=words,
        proofBytes=len(proof),
        proofSha256=DIGESTS[h],
        proofKeccak=hx(keccak(proof)),
        topics=logs[0]["topics"],
    )
    lab.stage = f"repeatProof{h}"
    lab.push(LINK, "prove", proof, words, seat=3 - seat, refused="AlreadyProven()")
    check(
        lab.receipts[-1]["calldata"] == receipt["calldata"]
        and lab.call(LINK, "latest") == before
        and lab.number(LINK, "proven", key) == 1,
        "proof staging altered checkpoint or replay state",
    )


def refuse_link(lab, label, data, reason="MissingProof()"):
    before = lab.call(LINK, "latest")
    transition = lab.call(LINK, "transition")
    installed = lab.call(r.DUTIES, "roster", r.prefix.FIRST + 1)
    lab.stage = label
    lab.push(LINK, "advance", data, seat=1, refused=reason)
    check(
        lab.call(LINK, "latest") == before
        and lab.call(LINK, "transition") == transition
        and lab.call(r.DUTIES, "roster", r.prefix.FIRST + 1) == installed,
        "partial state change",
    )


def controls(lab, proofs, packets):
    old, w = proofs[552]
    new, n = proofs[584]
    padded = n.copy()
    padded[11] |= 32
    before = lab.call(LINK, "latest")
    for label, proof, words in [
        ("otherRoster", new, w),
        ("lateForTimely", proofs[576][0], w),
        ("damagedProof", old[:-1] + bytes([old[-1] ^ 1]), w),
        ("paddedVoter", new, padded),
    ]:
        lab.stage = label
        lab.push(LINK, "prove", proof, words, seat=2, refused="WrongProof()")
        check(not lab.number(LINK, "proven", statement(words)), "unexpected cache hit")
    check(lab.call(LINK, "latest") == before, "proof changed the checkpoint")
    refuse_link(lab, "prematureRotation", packets[1][2], "BadSequence()")


def wrong_carry(data):
    (carry,) = decode([r.rotation_links.CROSS], data[1:])
    parent, setup, first, link = carry
    check(first[5] == 3 and first[6], "different carry")
    changed = (*first[:5], 2, *first[6:])
    return data[:1] + encode([r.rotation_links.CROSS], [(parent, setup, changed, link)])


def bad_duty(data, padded=False):
    """Change one original signature byte or submit the unoccupied index."""
    layout = r.rotation_links.shs_links.LINK
    (link,) = decode([layout], data[1:])
    frames = list(link[-1])
    i = next(i for i, f in enumerate(frames) if f[6])
    frame = list(frames[i])
    if padded:
        check(data[0] == 3, "expected the five-seat roster")
        frame[5] = 5
    else:
        frame[6] = frame[6][:-1] + bytes([frame[6][-1] ^ 1])
    frames[i] = frame
    return data[:1] + encode([layout], [(*link[:-1], frames)])


def install(lab, trial, program):
    contracts = r.bootstrap(lab, trial)
    lab.stage = "verifier"
    name = program["verifier"]
    lab.push(name, "constructor")
    check(r.codehash(lab, name).hex() == PROGRAM, "deployed verifier differs")
    lab.stage = "linkContract"
    lab.push(r.OPENINGS, "constructor")
    pin = r.tagged(
        "6529.LocalQuorumRotation.v1",
        ["bytes32"] * 4,
        [
            r.PLAN,
            r.codehash(lab, r.ROSTER),
            r.codehash(lab, r.OPENINGS),
            bytes.fromhex(PROGRAM),
        ],
    )
    lab.push(
        LINK,
        "constructor",
        *contracts,
        lab.addresses[r.OPENINGS],
        pin,
        trial.prior[0],
        lab.addresses[name],
    )
    check(
        lab.call(LINK, "PROGRAM").hex() == PROGRAM
        and decode(["address"], lab.call(LINK, "verifier"))[0] == lab.addresses[name],
        "wrong program binding",
    )
    r.application(lab, trial, LINK, pin, 5)
    r.install(lab, trial, 0, LINK)
    return pin


def replay(lab, trial, proofs, program, prestage):
    packets = r.packets()
    pin = install(lab, trial, program)
    controls(lab, proofs, packets)
    if prestage:
        # Neither valid result can substitute for the old-only qualification.
        stage(lab, 584, proofs)
        refuse_link(lab, "newRosterOnly", packets[0][2])
        stage(lab, 576, proofs)
        refuse_link(lab, "lateOnly", packets[0][2])
    for previous, epoch, data in packets:
        height = epoch * 8
        r.check_latest(lab, trial, LINK, 5, previous)
        if height == 584:
            # The voter moves to index 2 on day two. In the old list index 2
            # already voted, so the earlier first-inclusion check must fail.
            refuse_link(lab, "wrongCarryIndex", wrong_carry(data), "BadVote()")
            if not prestage:
                refuse_link(lab, "missingCarryProof", data)
                stage(lab, 576, proofs)
        if not prestage or height != 584:
            refuse_link(lab, f"missingProof{height}", data)
            stage(lab, height, proofs)
        if height == 552:
            refuse_link(lab, "badVoteSignature", bad_duty(data), "InvalidSignature()")
        if height == 592:
            refuse_link(
                lab, "unusedDutySeat", bad_duty(data, padded=True), "InvalidDuty()"
            )
        if height <= 584:
            check(
                lab.call(r.DUTIES, "roster", r.prefix.FIRST + 1) == r.shs.ZERO,
                "early activation",
            )
        lab.stage = f"to{height}"
        seat = 1 if height == 592 else 2
        reply, logs = lab.push(LINK, "advance", data, seat=seat, preview=3 - seat)
        r.direct_events(lab, trial, previous, epoch, data, reply, logs)
        lab.stage = f"duplicate{height}"
        r.shs.repeat(lab, LINK, data, "BadSequence()", reply)
        if height in trial.claims:
            r.read_nic(lab, trial, height)
    return {
        "bootstrap": hx(pin),
        "addresses": lab.addresses,
        "receipts": lab.receipts,
        "gasByStage": r.totals(lab.receipts),
        "mode": "LocalQuorumRotation",
    }


def compare(direct, assisted):
    def items(result, stage):
        return [x for x in result["receipts"] if x["stage"] == stage]

    for stage_name in ("prefix", "sharedContracts", "firstRoster"):
        ref = items(direct, stage_name)
        other = items(assisted, stage_name)
        check(
            ref
            and all(
                all(a[key] == b[key] for key in ("action", "size", "calldata", "gas"))
                for a, b in zip(ref, other, strict=True)
            ),
            "different shared input",
        )
    for height in (552, 584, 592):
        (a,), (b,) = [items(result, f"to{height}") for result in (direct, assisted)]
        keys = (
            "calldata",
            "root",
            "state",
            "history",
            "roster",
            "rule",
            "target",
            "support",
            "endorsing",
            "last",
            "evidenceSha256",
            "dutyCounts",
            "preview",
            "seat",
        )
        check(all(a[k] == b[k] for k in keys), "different authenticated state")
        check(
            [(log["topics"], log["data"]) for log in a["events"]]
            == [(log["topics"], log["data"]) for log in b["events"]],
            "different events",
        )
        if height != 592:
            (a,), (b,) = [
                items(result, f"nic{height}") for result in (direct, assisted)
            ]
            check(
                all(a[k] == b[k] for k in ("calldata", "nic", "raters", "root")),
                "different NIC",
            )
    summary = {}
    for name, result in (("direct", direct), ("assisted", assisted)):
        proofs = (
            [] if name == "direct" else ["prove552", "prove576", "prove584", "prove592"]
        )
        updates = ["to552", "to584", "to592"]
        success = [
            key for key, bill in result["gasByStage"].items() if bill["accepted"]
        ]
        refused = [row for row in result["receipts"] if not row["accepted"]]
        summary[name] = {
            "successful": r.phase(result, *success),
            "advanceOnly": r.phase(result, *updates),
            "includingProofs": r.phase(result, *updates, *proofs),
            "refused": {
                "calls": len(refused),
                "gas": sum(row["gas"] for row in refused),
            },
        }
    check(
        summary["direct"]["advanceOnly"]["gas"] == 13962890, "reference cost mismatch"
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("archive", "proofs", "build", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument(
        "--prestage",
        action="store_true",
        help="prove the new roster and late carry first",
    )
    args = parser.parse_args()
    check(not args.output.exists(), "output must be new")
    build = json.loads((args.build / "build.json").read_bytes())
    check(
        build["original"] == SHA and build["program"]["runtimeKeccak"] == PROGRAM,
        "wrong build",
    )
    proofs = load_proofs(args.proofs)
    trial = r.read(args.archive)
    direct = r.run(args.archive, args.build / "direct", direct=True)
    with chain() as rpc:
        lab = r.Meter(rpc, args.build / "assisted")
        assisted = replay(lab, trial, proofs, build["program"], args.prestage)
    summary = compare(direct, assisted)
    report = {
        "chainId": 31337,
        "hardfork": "prague",
        "synthetic": True,
        "summary": summary,
        "build": build,
        "direct": direct,
        "assisted": assisted,
        "prestage": args.prestage,
    }
    with args.output.open("x", encoding="utf8") as f:
        json.dump(report, f, indent=2)
    print(summary)
    print(sha256(args.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
