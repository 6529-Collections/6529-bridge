"""Verify sealed, projected SHS duties on a fresh local EVM. No signer or remote endpoint."""

from hashlib import sha256
import json
from pathlib import Path
import sys

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import _unique, blob, check, parse, u
from research.many_prefix import install as prefix
from research.many_prefix.source import read
from tools.r19.daily_cost import chain, hx
from tools.r19.shs_fixture import tagged
from .install import NAME, WIN, inputs, install
from .regression import Audit, flip

PINS = {
    2000: "53b2064b80e35a25d7993a03a0ddf3bb5d5c3ac74a2b8f36c45fb650291ffa29",
}


def seal(archive, pin_path, size):
    data = pin_path.read_bytes()
    check(sha256(data).hexdigest() == PINS[size], "wrong pinned archive")
    pins = parse(data)
    for name, digest in pins.items():
        check(Path(name).name == name and sha256((archive / name).read_bytes()).hexdigest() == digest,
              "different sealed input " + name)
    suffix = (archive / "suffix.json").read_bytes()
    check(sha256(suffix).hexdigest() == pins["suffix.json"], "different duty archive")
    return json.loads(suffix.decode("utf8"), object_pairs_hook=_unique)


def signature(table, record, role, duty, included, index, digest):
    page, row = divmod(index, 100)
    data = table.pages[page][184 * row:184 * (row + 1)]
    pos = 32 + 40 * (role - 1)
    leaf = duty - 288
    message = b"6529SHS1" + tagged("6529.NativeDuty.v1",
                                  ["bytes32", "bytes32", "uint8", "uint64", "bytes32", "uint32", "bytes32"],
                                  [table.config, table.assignment, role, duty, data[:32], leaf, digest])
    sig = blob(record["signature"], 2264)
    check((record["role"], record["index"], record["leaf"], record["duty_slot"], record["inclusion_slot"])
          == (role, index, leaf, duty, included) and blob(record["key_id"]) == data[:32]
          and blob(record["public"], 40) == data[pos:pos + 40] and blob(record["native_digest"]) == digest
          and blob(record["message"], 40) == message and sig[:4] == u(leaf, 4), "wrong signed message or leaf")
    return sig


def controls(lab, proposal, reveal, group, size):
    reject = lab.reject
    reject("proposal role", "InvalidSignature()", "checkProposal", *proposal[:-1], reveal[-1])
    reject("proposal root", "InvalidSignature()", "checkProposal", *proposal[:3], flip(proposal[3], 1), proposal[-1])
    reject("reveal role", "InvalidSignature()", "revealed", *reveal[:-1], proposal[-1])
    reject("opening", "BadReveal()", "revealed", *reveal[:2], flip(reveal[2], 1), *reveal[3:])
    reject("expired assignment", "InvalidDuty()", "revealed", 352, *reveal[1:])
    outsider = next(j for j in range(size) if j not in group[2])
    reject("oversize group", "InvalidDuty()", "checkVotes", *group[:2], group[2][:49], *group[3:8], group[8][:49])
    i, sig = group[2][:48], group[8][:48]
    group = (*group[:2], i, *group[3:8], sig)
    for label, err, pos, value in (
        ("nonmember", "InvalidDuty()", 2, [outsider, *i[1:]]),
        ("duplicate voter", "InvalidDuty()", 2, [i[0], i[0], *i[2:]]),
        ("out of range", "InvalidDuty()", 2, [size, *i[1:]]),
        ("wrong count", "InvalidDuty()", 8, sig[:-1]),
        ("different leaf", "WrongLeaf()", 8, [flip(sig[0], 3), *sig[1:]]),
        ("wrong signer", "InvalidSignature()", 8, [sig[1], *sig[1:]]),
        ("bad signature", "InvalidSignature()", 8, [*sig[:-1], flip(sig[-1], 2263)]),
        ("short signature", "WrongEncoding()", 8, [sig[0][:-1], *sig[1:]]),
        ("same-slot inclusion", "InvalidDuty()", 1, group[0]),
        ("before day", "InvalidDuty()", 0, 287),
        ("target", "InvalidSignature()", 7, flip(group[7], 0)),
        ("source", "InvalidSignature()", 6, flip(group[6], 0)),
        ("parent", "InvalidSignature()", 4, flip(group[4], 0)),
    ):
        altered = list(group)
        altered[pos] = value
        reject(label, err, "checkVotes", *altered)


def batch(lab, weights, network, targets, seeds, row, prior):
    duty = prior["slot"]
    epoch = duty // 8
    source = row["before"]["justified"]
    parent = blob(row["parent"])
    common = seeds[epoch], parent, source["epoch"], blob(source["root"]), targets[epoch]
    members, = decode(["uint32[]"], lab.call(WIN, "committeeAt", duty, seeds[epoch]))
    ordered = sorted(members)
    indices = [vote["index"] for vote in row["votes"]]
    check(list(members) == prior["duties"] and indices == (ordered[1:] if duty == 311 else ordered),
          "different signed participant set")
    digest = tagged("6529.ChainVote.v1",
                    ["bytes32", "uint64", "bytes32", "uint64", "bytes32", "uint64", "bytes32", "bytes32"],
                    [network, duty, *common[1:4], epoch, targets[epoch], lab.table.roster])
    signatures = []
    for v in row["votes"]:
        i = v["index"]
        check(v["slot"] == duty and v["source"] == source and v["head"] == row["parent"]
              and v["target"] == dict(epoch=epoch, root=hx(targets[epoch]))
              and blob(v["roster_root"]) == lab.table.roster, "wrong vote context")
        sig = signature(lab.table, v["duty"], 1, duty, duty + 1, i, digest)
        signatures.append(sig)
        if i % 256 in (0, 255) or i == len(weights) - 1:
            result = lab.call(NAME, "checkVote", duty, duty + 1, i, *common, sig)
            check(result == digest + u(weights[i], 32), "single vote differs")
    width = 46 if len(weights) == 2000 else 39
    calls = 0
    total = 0
    for offset in range(0, len(indices), width):
        selected = indices[offset:offset + width]
        args = (duty, duty + 1, selected, *common, signatures[offset:offset + width])
        if duty in (311, 312):
            sender = 1 + (duty + calls) % 2
            result, events = lab.push(NAME, "checkVotes", *args, seat=sender, preview=3 - sender)
            check(not events and lab.receipts[-1]["size"] <= 125000, "unexpected vote receipt")
            lab.receipts[-1].update(duty=duty, offset=offset, signatures=len(selected))
        else:
            result = lab.call(NAME, "checkVotes", *args)
        weight = sum(weights[i] for i in selected)
        check(result == digest + u(weight, 32), "different vote weight or digest")
        calls += 1
        total += weight
    return (duty, duty + 1, indices, *common, signatures), total, calls


def check_file(handle, expected):
    check(handle.read(4) == u(len(expected), 4) and handle.read(len(expected)) == expected, "wrong binary record")


def check_suffix(lab, archive, suffix, weights):
    size = len(weights)
    check(suffix["voteFormat"] == "SHV2" and suffix["W"] == suffix["X"] == sum(weights)
          and suffix["F"] == 0 and suffix["synthetic"] is True, "wrong trial")
    seeds = {e: lab.call(WIN, "initialSeed", e) for e in (36, 37)}
    parent, previous = lab.call(WIN, "head"), lab.call(WIN, "mix")
    network = lab.call(NAME, "network")
    targets, totals, before = {}, {}, {}
    rows = suffix["blocks"]
    count = calls = 0
    with (archive / "bodies.bin").open("rb") as bodies, (archive / "sidecars.bin").open("rb") as sidecars, \
            (archive / "proposals.bin").open("rb") as proposals:
        for slot, b in zip(range(288, 329), rows, strict=True):
            epoch, i, root = slot // 8, b["proposer_index"], blob(b["root"])
            if slot % 8 == 0:
                targets[epoch] = root
            check(b["slot"] == slot and b["epoch"] == epoch and b["day"] == 20747
                  and blob(b["parent"]) == parent and blob(b["previous_mix"]) == previous
                  and blob(b["seed_mix"]) == seeds[epoch], "different trial branch")
            digest = tagged("6529.ChainProposal.v1", ["bytes32", "uint64", "bytes32"], [network, slot, root])
            proposal = (slot, seeds[epoch], i, root, signature(lab.table, b["proposal"], 2, slot, slot, i, digest))
            check(lab.call(NAME, "checkProposal", *proposal) == b"", "wrong proposal")
            digest = tagged("6529.ChainRandao.v1", ["bytes32", "uint64"], [network, epoch])
            reveal = (slot, i, blob(b["opening"]), previous, signature(lab.table, b["randao"], 3, slot, slot, i, digest))
            previous = lab.call(NAME, "revealed", *reveal)
            check(previous == blob(b["mix"]), "different mix")
            parent = root
            if slot % 8 == 7:
                seeds[epoch + 2] = previous
            side = reveal[-1]
            if slot > 288:
                target = (slot - 1) // 8
                sub = totals.get(target, 0)
                check(sub == b["before"]["current_weight"], "wrong pre-inclusion weight")
                if slot % 8 == 0:
                    before[slot] = sub
                group, weight, pieces = batch(lab, weights, network, targets, seeds, b, rows[slot - 289])
                totals[target] = sub + weight
                field = "previous_weight" if slot % 8 == 0 else "current_weight"
                check(totals[target] == b["after"][field], "wrong post-inclusion weight")
                count += len(group[2])
                calls += pieces
                side += b"".join(group[-1])
                if slot == 313:
                    controls(lab, proposal, reveal, group, size)
            check_file(proposals, proposal[-1])
            check_file(sidecars, side)
            check_file(bodies, blob(b["body"], None))
        check(not any(f.read(1) for f in (bodies, sidecars, proposals)), "extra binary data")
    absent = suffix["absent"]["index"]
    check(count == suffix["votes"] == 5 * size - 1 and suffix["signed"] == count + 2 * len(rows)
          and totals == {e: sum(weights) - (weights[absent] if e == 38 else 0) for e in range(36, 41)},
          "wrong final vote accounting")
    return dict(before=before, totals=totals, votes=count, proposals=len(rows), reveals=len(rows), batches=calls,
                absent=absent, absentWeight=weights[absent])


def run(archive, pins, old, new, output, size):
    suffix = seal(archive, pins, size)
    with chain() as rpc:
        lab = Audit(rpc, old)
        lab.cases = {}
        lab.table, _, _ = inputs(archive, size)
        prior = prefix(lab, archive, size)
        first = len(lab.receipts)
        lab.out = new
        manifest = install(lab, archive, size)
        check(manifest == blob(suffix["manifest_pin"]), "wrong registered grant")
        print("registration ready", hx(manifest), flush=True)
        results = check_suffix(lab, archive, suffix, prior["weights"])
        results.update(manifest=read(archive / "manifest.json", size)["manifest_pin"],
                       archiveDigest=PINS[size], refused=lab.cases, receipts=lab.receipts[first:])
        with output.open("x", encoding="utf8") as f:
            json.dump(results, f, indent=2)
        print(results["votes"], results["batches"], len(results["refused"]), results["before"])


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:6]), int(sys.argv[6]))
