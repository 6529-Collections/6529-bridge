"""Disposable synthetic duty checks. No SHS finality or execution assertion."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import blob, check, parse, u
from research.thousand_prefix import install as prefix
from research.thousand_prefix.source import CONFIG, HEAD, fixed
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import Lab
from tools.r19.shs_fixture import tagged
from .install import inputs, install

SUFFIX = "ecf2ff83f6ecec3d721858055408689fd4105e76633388c528940ef2dd651c0f"
NAME = "ThousandDuties"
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
    check(indices == sorted(i for i in members if (duty, i) != (311, min(members))), "different omitted participant")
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
        if i in (0, 255, 256, 511, 512, 767, 768, 999):
            answer = lab.call(NAME, "checkVote", duty, duty + 1, i, *common, sig)
            check(answer == digest + u(weights[i], 32), "wrong single-vote result")
        signatures.append(sig)
    for offset in range(0, len(indices), 48):
        chunk = indices[offset:offset + 48]
        batch = (duty, duty + 1, chunk, *common, signatures[offset:offset + 48])
        result = digest + u(sum(weights[i] for i in chunk), 32)
        if duty in (311, 312):
            sender = 1 + (offset // 48 + duty) % 2
            answer, events = lab.push(NAME, "checkVotes", *batch, seat=sender, preview=3 - sender)
            check(answer == result and not events, "different preview or receipt")
        else:
            check(lab.call(NAME, "checkVotes", *batch) == result, "wrong vote batch")
    return (duty, duty + 1, indices, *common, signatures), sum(weights[i] for i in indices)


def flip(data, offset):
    return data[:offset] + bytes([data[offset] ^ 1]) + data[offset + 1:]


class Audit(Lab):
    """Check the same installer, exercising failed calls at intermediate states."""

    def reject(self, label, expected, method, *fields):
        data = calldata(self.artifacts[NAME], method, *fields)
        check((len(data) - 2) // 2 <= 125000, "negative control too large")
        tx = {"from": self.users[2], "to": self.addresses[NAME], "data": data, "gas": hex(16_000_000)}
        self.rpc("eth_call", tx, "latest", expected_error=hx(keccak(expected.encode())[:4]))
        self.cases[label] = expected

    def push(self, name, method, *args, **kwargs):
        if name == NAME and method == "register":
            hashes, heads, proof = args
            self.reject("premature page", "WrongPage()", "openPage", 0, self.table.pages[0])
            for label, err, rows, openings, evidence in (
                ("grant row hash", "WrongRecord()", hashes[::-1], heads, proof),
                ("opening hash", "WrongRecord()", hashes, heads[::-1], proof),
                ("omitted seat", "BadSetup()", hashes[:-1], heads, proof),
                ("wrong block", "WrongBlock()", hashes, heads, flip(proof, 6)),
                ("wrong day", "WrongKey()", hashes, heads, flip(proof, 508)),
                ("wrong sibling", "InvalidProof()", hashes, heads, flip(proof, len(proof) - 1)),
                ("omitted proof", "InvalidProof()", hashes, heads, b""),
            ):
                self.reject(label, err, "register", rows, openings, evidence)
        if name == NAME and method == "openPage" and args[0] == 0:
            packed = args[1]
            old = self.table.pages[9]
            self.reject("repeated page", "WrongPage()", "openPage", 9, old)
            for label, err, data in (
                ("wrong ID", "WrongPage()", flip(packed, 0)),
                ("wrong role", "WrongPage()", packed[:32] + packed[72:112] + packed[32:72] + packed[112:]),
                ("local duplicate", "WrongRoleKey()", packed[:72] + packed[32:72] + packed[112:]),
                ("prior page duplicate", "WrongRoleKey()", packed[:32] + old[32:72] + packed[72:]),
                ("empty key", "WrongRoleKey()", packed[:32] + bytes(40) + packed[72:]),
                ("short page", "WrongPage()", packed[:-184]),
                ("last head", "WrongPage()", flip(packed, len(packed) - 1)),
            ):
                self.reject(label, err, "openPage", 0, data)
            self.reject("partial manifest", "InvalidDuty()", "revealed", 288, 999, u(1, 32), bytes(32), bytes(2264))
        ans = super().push(name, method, *args, **kwargs)
        if name == NAME:
            check(self.receipts[-1]["size"] <= 125000, "oversize transaction")
            if method == "register":
                self.reject("duplicate registration", "BadSetup()", "register", *args)
        return ans


def controls(lab, proposal, reveal, group):
    reject = lab.reject
    reject("proposal role", "InvalidSignature()", "checkProposal", *proposal[:-1], reveal[-1])
    reject("proposal root", "InvalidSignature()", "checkProposal", *proposal[:3], flip(proposal[3], 1), proposal[-1])
    reject("reveal role", "InvalidSignature()", "revealed", *reveal[:-1], proposal[-1])
    reject("opening", "BadReveal()", "revealed", *reveal[:2], flip(reveal[2], 1), *reveal[3:])
    reject("expired assignment", "InvalidDuty()", "revealed", 352, *reveal[1:])
    outsider = next(j for j in range(1000) if j not in group[2])
    reject("oversize group", "InvalidDuty()", "checkVotes", *group[:2], group[2][:49], *group[3:8], group[8][:49])
    i, sig = group[2][:48], group[8][:48]
    group = (*group[:2], i, *group[3:8], sig)

    for label, err, pos, value in (
        ("nonmember", "InvalidDuty()", 2, [outsider, *i[1:]]),
        ("duplicate", "InvalidDuty()", 2, [i[0], i[0], *i[2:]]),
        ("out of range", "InvalidDuty()", 2, [1000, *i[1:]]),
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



def run(archive, prefix_out, roles_out):
    data = (archive / "suffix.json").read_bytes()
    check(sha256(data).hexdigest() == SUFFIX, "different duty archive")
    suffix = json.loads(data)
    manifest = parse(fixed(archive / "manifest.json"))
    grant = manifest["grant"]
    network = blob(manifest["config"]["network"])
    with chain() as rpc:
        lab = Audit(rpc, prefix_out)
        checked = prefix(lab, archive)
        first = len(lab.receipts)
        lab.out = roles_out
        lab.table, _, _ = inputs(archive)
        lab.cases = {}
        check(install(lab, archive) == blob(suffix["manifest_pin"]), "wrong trial")
        parent, previous = HEAD, lab.call(WIN, "mix")
        seeds = {e: lab.call(WIN, "initialSeed", e) for e in (36, 37)}
        checkpoints, totals, count = {}, {}, 0
        blocks = suffix["blocks"]
        for slot, b in zip(range(288, 321), blocks, strict=True):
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
                    controls(lab, proposal, reveal, args)
        total = sum(checked["weights"])
        missing = suffix["absent"]["index"]
        check(count == 3999 and totals == {e: total - (checked["weights"][missing] if e == 38 else 0)
                                          for e in range(36, 40)}, "wrong duty weights")
        return dict(sourceSha256=SUFFIX, votes=count, proposals=33, reveals=33, groups=32, batches=96,
                    weights=totals, refusals=lab.cases, receipts=lab.receipts[first:])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "prefix_out", "roles_out", "output"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    results = run(a.archive, a.prefix_out, a.roles_out)
    with a.output.open("x", encoding="utf8") as f:
        json.dump(results, f, indent=2)
    print(results["votes"], len(results["refusals"]), [r["gas"] for r in results["receipts"]])
