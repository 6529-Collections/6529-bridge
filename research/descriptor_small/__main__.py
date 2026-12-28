"""Replay the direct 02b evidence and calculate its read-only public statement on local Anvil."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import ROOT, calldata, raw
from tools.r19.shs_cost import NIC, REGISTERED, Lab, fixed, install
from tools.r19.shs_link_cost import check_result

from .statement import ALTERED, EXPECTED, PROFILE_SHA, digest, prepare

LABEL = "SmallDescriptor"
CALC_SHA = "46669a06467e4f259cdb9e78ef00cb839f552691eb649cd1feb8fcbdf6e11d98"
CALC_ABI = "7188e1b838b2fb498495f06e696d3a096549fd29f092c42fc73df3f6f01845f5"
INIT_SHA = "b650aff7368fbf37de4dd72d8d2828e10326a4421df7d2b3443a3b18e8be3d0f"
RUNTIME = "0xf66709aed00bd1cbe9d4b326fa84bd6b1c068e22220e094470d49be075e4f780"
CALL_SHA = {
    "prepare": "52152febfc3e32240ac8a6edc1ebdaeece271b2477c5b6beb1c8335f3f201999",
    "project": "88bca6755cb2620a025aba8944d0efe53aea4e92aae2925491f61531800add00",
}
ARTIFACTS = {
    "BlsWindow": "9a473436255724da6594cf540200f61c777d3916b568fcaa148216824c0a9c80",
    "ShsLink": "101a97f7bc73d393848f19354b8e83bf6eab51d7e3f808f94a5659f11904f6f0",
    "TrialDuties": "9e4c17c5806a6b6038ff9a40dbdb2ba9ad0bb5634fbd7b837bdc10c46d9a4fc6",
    "StateFacts": "2467e96399c62f6931376e128c9d654756fa7632aff0891c1928a0cec55fa692",
}


def check_artifacts(reference, calculator):
    fixed(ROOT / "fixtures/r19/lean-xmss/init.bin", INIT_SHA)
    for name, pin in ARTIFACTS.items():
        fixed(reference / (name + ".sol") / (name + ".json"), pin)
    artifact = json.loads(
        (calculator / (LABEL + ".sol") / (LABEL + ".json")).read_bytes()
    )
    abi = json.dumps(artifact["abi"], sort_keys=True, separators=(",", ":")).encode()
    check(
        sha256(raw(artifact["bytecode"]["object"])).hexdigest() == CALC_SHA
        and sha256(abi).hexdigest() == CALC_ABI,
        "different calculator creation code or ABI",
    )


def replace(row, i, v):
    return (*row[:i], v, *row[i + 1 :])


def flip(b):
    return b[:-1] + bytes([b[-1] ^ 1])


def controls(lab, day, heads, base, compact, full, pi):
    checks = {}

    def refuse(name, method, args, error, extra=""):
        tx = {
            "data": calldata(lab.artifacts[LABEL], method, *args) + extra,
            "from": lab.users[1],
            "gas": hex(16_000_000),
        }
        if method != "constructor":
            tx["to"] = lab.addresses[LABEL]
        exp = hx(keccak((error + "()").encode())[:4])
        check(lab.rpc("eth_call", tx, "latest", expected_error=exp), name)
        checks[name] = error

    d = lab.addresses["TrialDuties"]
    grants = day[2]
    refuse(
        "opening head",
        "constructor",
        (d, day, replace(heads, 1, flip(heads[1]))),
        "BadSetup",
    )
    refuse(
        "grant reorder",
        "constructor",
        (d, replace(day, 2, grants[::-1]), heads),
        "BadSetup",
    )
    refuse(
        "grant range",
        "constructor",
        (d, replace(day, 2, replace(grants, 0, replace(grants[0], 2, 63))), heads),
        "BadSetup",
    )
    refuse("extra suffix", "project", (full,), "BadFrame", "00")
    refuse("extra digest", "prepare", (base, compact), "BadFrame", "00")

    def negative(label, body, reason):
        refuse(label, "project", (body,), reason)

    for i in range(4):
        negative(
            f"ancestor {i}",
            replace(full, 3, replace(full[3], i, flip(full[3][i]))),
            "WrongHistory",
        )
    for i in range(6):
        negative(
            f"predecessor opening {i}",
            replace(full, 4, replace(full[4], i, flip(full[4][i]))),
            "InvalidProof",
        )
    negative(
        "frontier",
        replace(full, 5, replace(full[5], 0, flip(full[5][0]))),
        "BadFrontier",
    )
    negative("middle", replace(full, 2, flip(full[2])), "WrongAncestor")
    for i, (header, state, proof) in enumerate(full[6]):

        def substitute(values, index=i):
            return replace(full, 6, replace(full[6], index, values))

        negative(f"FFG {i}", substitute((header, state, flip(proof))), "InvalidProof")
        negative(
            f"descriptor {i}",
            substitute((replace(header, 2, flip(header[2])), state, proof)),
            "WrongBlock",
        )
        negative(
            f"opening {i}",
            substitute((replace(header, 1, flip(header[1])), state, proof)),
            "BadOpening",
        )
        negative(
            f"proposer {i}",
            substitute((replace(header, 0, (header[0] + 1) % 6), state, proof)),
            "WrongProposer",
        )
        negative(
            f"history {i}",
            substitute((header, replace(state, 15, flip(state[15])), proof)),
            "BadHistory",
        )
        negative(
            f"rule {i}", substitute((header, replace(state, 1, 3), proof)), "BadFrame"
        )
        negative(
            f"roster {i}",
            substitute((header, replace(state, 11, flip(state[11])), proof)),
            "BadFrame",
        )
    # A proposal signature is detached from its own block, unlike the
    # sidecar descriptor. A changed hash must change the statement.
    h, s, p = full[6][0]
    changed = replace(h, 3, flip(h[3]))
    full2 = replace(full, 6, replace(full[6], 0, (changed, s, p)))
    compact2 = replace(compact, 0, (changed, compact[0][1]))
    result = lab.call(LABEL, "project", full2)
    pi2 = lab.call(LABEL, "prepare", base, compact2)
    check(
        result[:32] == pi2 != pi
        and result[32:] == lab.call(LABEL, "project", full)[32:],
        "detached hash handling",
    )
    return checks, pi2


def run(archive, profile, reference, calculator, work):
    check_artifacts(reference, calculator)
    rows, records, day, heads, packet, base, compact, full, sigs, metadata = prepare(
        archive, profile
    )
    check(
        not work.resolve().is_relative_to(ROOT),
        "choose a fresh directory outside the checkout",
    )
    work.mkdir(parents=True)
    with chain() as rpc:
        lab = Lab(rpc, reference)
        _, _, claim, weights = install(lab, direct=True, trial=REGISTERED)
        check(
            weights == [17000, 18000, 19000, 18500, 16500, 17500], "different weights"
        )
        print("old setup", len(lab.receipts), flush=True)
        lab.out = calculator
        code, events = lab.push(
            LABEL, "constructor", lab.addresses["TrialDuties"], day, heads
        )
        check(not events and hx(keccak(code)) == RUNTIME, "unexpected event or runtime")
        print("setup bytes", len(code), flush=True)
        before = lab.call("ShsLink", "latest")
        trace = lab.call(LABEL, "inspect", base, compact)
        check(trace == b"".join(records), "different frame preimages")
        pi, events = lab.push(LABEL, "prepare", base, compact, seat=1, preview=2)
        check(
            not events and hx(pi) == EXPECTED and pi == digest(records),
            "different digest",
        )
        projected, events = lab.push(LABEL, "project", full, seat=2, preview=1)
        values = decode(["bytes32"] * 4 + ["uint64"] * 3 + ["bytes32"], projected)
        check(
            not events
            and values
            == (
                pi,
                raw(rows[8]["root"]),
                raw(rows[24]["root"]),
                raw(rows[32]["root"]),
                89000,
                87500,
                106500,
                raw(rows[16]["root"]),
            ),
            "different projection",
        )
        check(lab.call("ShsLink", "latest") == before, "changed direct link")
        print(
            "PI",
            hx(pi),
            "projection",
            [(r["action"], r["gas"], r["size"]) for r in lab.receipts[-3:]],
            flush=True,
        )
        negatives, altered = controls(lab, day, heads, base, compact, full, pi)
        check(
            len(negatives) == 80 and hx(altered) == ALTERED,
            "different refusal set or altered statement",
        )
        check(lab.call("ShsLink", "latest") == before, "reference changed by controls")
        for method, args in (("prepare", (base, compact)), ("project", (full,))):
            data = raw(calldata(lab.artifacts[LABEL], method, *args))
            check(
                all(
                    sigs[ix : ix + 2264] not in data for ix in range(0, len(sigs), 2264)
                ),
                "signature transported",
            )
            check(sha256(data).hexdigest() == CALL_SHA[method], "wrong call bytes")
        result, logs = lab.push("ShsLink", "advance", packet, seat=2, preview=1)
        state = check_result(lab, packet, result, logs, rows, 264, 37)
        check(state[1] == values[1], "different raw root")
        value, events = lab.push("StateFacts", "value", state[1], NIC, claim, seat=1)
        check(
            not events
            and decode(["bool", "bytes"], value)
            == (
                True,
                bytes.fromhex("07040001")
                + (36).to_bytes(16, "big")
                + (1).to_bytes(8, "big"),
            ),
            "wrong raw NIC",
        )
        print(
            "raw",
            [(r["action"], r["gas"], r["size"]) for r in lab.receipts[-2:]],
            flush=True,
        )
        report = {
            "public32": hx(pi),
            "altered": hx(altered),
            "proofVerifiedOnChain": False,
            "calculatorCreationSha256": CALC_SHA,
            "runtimeBytes": len(code),
            "projection": hx(projected),
            "signaturesOmitted": len(sigs),
            "referenceAdvanced": True,
            "receipts": lab.receipts,
            "controls": negatives,
            "sourceSha256": REGISTERED.source_sha,
            "referenceArtifacts": ARTIFACTS,
            "runtimeKeccak": hx(keccak(code)),
            "profileSha256": PROFILE_SHA,
            "signatureSha256": sha256(sigs).hexdigest(),
            "metadataSha256": sha256(metadata).hexdigest(),
        }
    (work / "input.bin").write_bytes(metadata)

    def charge(rows):
        return {
            "calls": len(rows),
            "gas": sum(r["gas"] for r in rows),
            "inputBytes": sum(r["size"] for r in rows),
        }

    r = report["receipts"]
    check(len(r) == 35 and all(row["accepted"] for row in r), "incomplete replay")
    report["summary"] = {
        name: charge(steps)
        for name, steps in [
            ("sharedSetup", r[:28]),
            ("rawExtraSetup", r[28:30]),
            ("projectionExtraSetup", r[30:31]),
            ("digestOnly", r[31:32]),
            ("projection", r[32:33]),
            ("raw", r[33:34]),
            ("rawNic", r[34:35]),
        ]
    }
    print(report["summary"])
    (work / "results.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Sealed Trial 02b suffix.json")
    parser.add_argument(
        "profile", type=Path, help="Independent 02b public input directory"
    )
    parser.add_argument(
        "--reference",
        type=Path,
        required=True,
        help="Original ShsLink reference artifact directory",
    )
    parser.add_argument(
        "calculator", type=Path, help="Fresh SmallDescriptor build output"
    )
    parser.add_argument(
        "work", type=Path, help="New output directory outside this checkout"
    )
    run(**vars(parser.parse_args()))
