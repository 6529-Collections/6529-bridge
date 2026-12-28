"""Disposable synthetic duty checks. No SHS finality or execution assertion."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import blob, check, parse, u
from research.seats_prefix import install as prefix
from research.seats_prefix.source import CONFIG, HEAD, fixed
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import ROOT, calldata
from tools.r19.shs_cost import Lab
from tools.r19.shs_fixture import tagged
from .install import inputs, install

SUFFIX = "77c9f72db603895855c9fdaa59b2583d389672520b3a578d4042aef17b44ad85"
NAME = "SeatsDuties"
WIN = "BlsWindow"


def signature(grant, record, role, duty, included, index, digest):
    """Compare the role, exact key and complete 40-byte duty message independently."""
    row = grant["rows"][index]
    leaf = duty - 288
    msg = b"6529SHS1" + tagged("6529.NativeDuty.v1",
                              ["bytes32", "bytes32", "uint8", "uint64", "bytes32", "uint32", "bytes32"],
                              [CONFIG, blob(grant["pin"]), role, duty, blob(row["key_id"]), leaf, digest])
    key = row[("vote", "proposal", "randao")[role - 1]]
    check((record["role"], record["index"], record["leaf"], record["duty_slot"], record["inclusion_slot"])
          == (role, index, leaf, duty, included) and record["key_id"] == row["key_id"]
          and record["public"] == key and blob(record["native_digest"]) == digest
          and blob(record["message"], 40) == msg, "wrong native duty")
    sig = blob(record["signature"], 2264)
    check(sig[:4] == u(leaf, 4), "wrong signature leaf")
    return sig


def votes(lab, grant, weights, block, seed, network, target):
    duty = block["slot"] - 1
    members, = decode(["uint32[]"], lab.call(WIN, "committeeAt", duty, seed))
    indices = [v["index"] for v in block["votes"]]
    check(indices == sorted(i for i in members if (duty, i) != (311, 1)), "different omitted participant")
    source = block["before"]["justified"]
    parent = blob(block["parent"])
    digest = tagged("6529.ChainVote.v1",
                    ["bytes32", "uint64", "bytes32", "uint64", "bytes32", "uint64", "bytes32", "bytes32"],
                    [network, duty, parent, source["epoch"], blob(source["root"]), duty // 8,
                     target, blob(grant["roster_root"])])
    signatures = []
    common = (seed, parent, source["epoch"], blob(source["root"]), target)
    for vote in block["votes"]:
        i = vote["index"]
        check(vote["source"] == source and vote["target"] == dict(epoch=duty // 8, root=hx(target))
              and vote["head"] == block["parent"] and vote["slot"] == duty
              and vote["roster_root"] == grant["roster_root"], "wrong native vote context")
        sig = signature(grant, vote["duty"], 1, duty, duty + 1, i, digest)
        answer = lab.call(NAME, "checkVote", duty, duty + 1, i, *common, sig)
        check(answer == digest + u(weights[i], 32), "wrong single-vote result")
        signatures.append(sig)
    args = (duty, duty + 1, indices, *common, signatures)
    weight = sum(weights[i] for i in indices)
    result = digest + u(weight, 32)
    check(lab.call(NAME, "checkVotes", *args) == result, "wrong vote batch")
    if duty in (311, 312):
        sender = duty - 310
        answer, events = lab.push(NAME, "checkVotes", *args, seat=sender, preview=3 - sender)
        check(answer == result and not events, "different preview or receipt")
    return args, weight


def flip(data, offset):
    return data[:offset] + bytes([data[offset] ^ 1]) + data[offset + 1:]


def controls(lab, archive, proposal, reveal, group):
    cases = {}

    def reject(label, expected, method, *fields):
        data = calldata(lab.artifacts[NAME], method, *fields)
        tx = {"data": data, "from": lab.users[2], "gas": hex(16_000_000)}
        if method != "constructor":
            tx["to"] = lab.addresses[NAME]
        lab.rpc("eth_call", tx, "latest", expected_error=hx(keccak(expected.encode())[:4]))
        cases[label] = expected

    compact, proof, _, _ = inputs(archive)
    init = (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes()
    for label, err, table, registration in (
        ("wrong key bytes", "WrongRecord()", flip(compact, 32), proof),
        ("swapped roles", "WrongRecord()", compact[:32] + compact[72:112] + compact[32:72] + compact[112:], proof),
        ("reused key", "WrongRecord()", compact[:72] + compact[32:72] + compact[112:], proof),
        ("reordered rows", "WrongRecord()", compact[184:368] + compact[:184] + compact[368:], proof),
        ("missing row", "BadSetup()", compact[:-184], proof),
        ("last opening", "WrongRecord()", flip(compact, len(compact) - 1), proof),
        ("wrong block", "WrongBlock()", compact, flip(proof, 6)),
        ("different day key", "WrongKey()", compact, flip(proof, 508)),
        ("bad sibling", "InvalidProof()", compact, flip(proof, len(proof) - 1)),
        ("missing registration", "InvalidProof()", compact, b""),
    ):
        reject(label, err, "constructor", lab.addresses[WIN], table, init, registration)
    reject("proposal role", "InvalidSignature()", "checkProposal", *proposal[:-1], reveal[-1])
    reject("proposal root", "InvalidSignature()", "checkProposal", *proposal[:3], flip(proposal[3], 1), proposal[-1])
    reject("reveal role", "InvalidSignature()", "revealed", *reveal[:-1], proposal[-1])
    reject("opening", "BadReveal()", "revealed", *reveal[:2], flip(reveal[2], 1), *reveal[3:])
    reject("expired assignment", "InvalidDuty()", "revealed", 352, *reveal[1:])
    i, sig = group[2], group[-1]
    outsider = next(j for j in range(64) if j not in i)
    for label, err, pos, value in (
        ("nonmember", "InvalidDuty()", 2, [outsider, *i[1:]]),
        ("duplicate", "InvalidDuty()", 2, [i[0], i[0], *i[2:]]),
        ("out of range", "InvalidDuty()", 2, [64, *i[1:]]),
        ("wrong count", "InvalidDuty()", 8, sig[:-1]),
        ("different leaf", "WrongLeaf()", 8, [flip(sig[0], 3), *sig[1:]]),
        ("wrong signer", "InvalidSignature()", 8, [sig[1], *sig[1:]]),
        ("bad signature", "InvalidSignature()", 8, [*sig[:-1], flip(sig[-1], 2263)]),
        ("truncated signature", "WrongEncoding()", 8, [sig[0][:-1], *sig[1:]]),
        ("same-slot inclusion", "InvalidDuty()", 1, group[0]),
        ("before day", "InvalidDuty()", 0, 287),
        ("target", "InvalidSignature()", 7, flip(group[7], 0)),
        ("source", "InvalidSignature()", 6, flip(group[6], 0)),
        ("parent", "InvalidSignature()", 4, flip(group[4], 0)),
    ):
        altered = list(group)
        altered[pos] = value
        reject(label, err, "checkVotes", *altered)
    return cases


def run(archive, prefix_out, roles_out):
    data = (archive / "suffix.json").read_bytes()
    check(sha256(data).hexdigest() == SUFFIX, "different duty archive")
    suffix = parse(data)
    manifest = parse(fixed(archive / "manifest.json"))
    grant = manifest["grant"]
    network = blob(manifest["config"]["network"])
    with chain() as rpc:
        lab = Lab(rpc, prefix_out)
        checked = prefix(lab, archive)
        lab.out = roles_out
        check(install(lab, archive) == blob(suffix["manifest_pin"]), "wrong trial")
        parent, previous = HEAD, lab.call(WIN, "mix")
        seeds = {e: lab.call(WIN, "initialSeed", e) for e in (36, 37)}
        checkpoints, totals, count = {}, {}, 0
        blocks = suffix["blocks"]
        for slot, b in zip(range(288, 329), blocks, strict=True):
            epoch, i, root = slot // 8, b["proposer_index"], blob(b["root"])
            if slot % 8 == 0:
                checkpoints[epoch] = root
            check(b["slot"] == slot and b["epoch"] == epoch and b["day"] == 20747
                  and blob(b["parent"]) == parent and blob(b["previous_mix"]) == previous
                  and blob(b["seed_mix"]) == seeds[epoch], "different trial branch")
            proposal_digest = tagged("6529.ChainProposal.v1", ["bytes32", "uint64", "bytes32"], [network, slot, root])
            proposal = (slot, seeds[epoch], i, root, signature(grant, b["proposal"], 2, slot, slot, i, proposal_digest))
            check(lab.call(NAME, "checkProposal", *proposal) == b"", "wrong proposal")
            mix_digest = tagged("6529.ChainRandao.v1", ["bytes32", "uint64"], [network, epoch])
            reveal = (slot, i, blob(b["opening"]), previous, signature(grant, b["randao"], 3, slot, slot, i, mix_digest))
            previous = lab.call(NAME, "revealed", *reveal)
            check(previous == blob(b["mix"]), "different opening mix")
            parent = root
            if slot % 8 == 7:
                seeds[epoch + 2] = previous
            if slot > 288:
                target = (slot - 1) // 8
                args, weight = votes(lab, grant, checked["weights"], b, seeds[target], network, checkpoints[target])
                totals[target] = totals.get(target, 0) + weight
                count += len(args[2])
                if slot == 313:
                    cases = controls(lab, archive, proposal, reveal, args)
        check(count == 319 and totals == {36: 2204448, 37: 2204448, 38: 2175891, 39: 2204448, 40: 2204448},
              "wrong duty weights")
        return dict(sourceSha256=SUFFIX, votes=count, proposals=41, reveals=41, groups=40, weights=totals,
                    refusals=cases, receipts=lab.receipts[-3:])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "prefix_out", "roles_out", "output"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    results = run(a.archive, a.prefix_out, a.roles_out)
    with a.output.open("x", encoding="utf8") as f:
        json.dump(results, f, indent=2)
    print(results["votes"], len(results["refusals"]), [r["gas"] for r in results["receipts"]])
