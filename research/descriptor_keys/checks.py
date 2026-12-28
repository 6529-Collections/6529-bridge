"""Read-only comparison against closed synthetic profiles. Never proves acceptance."""

from hashlib import sha256
from pathlib import Path
import json
import sys

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check, blob, _unique, u
from tools.r19.shs_cost import Lab, chain, hx
from tools.r19.sepolia import calldata
from .build import role
from .install import install, READER

EXPECTED = {
    1000: "af1b4f1a1c559f63d865088df2e55a08e692b0bae15afeee9d1302db877b93b0",
    2000: "e55551f28910f010f4a8ea6056a146e48ebdbab1bca08b782522ffbde9a6ecd9",
}


def pinned(path, digest):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == digest, "wrong input " + path.name)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)


def context(blocks, slot):
    b = blocks[slot - 288]
    parent = blocks[slot - 289]
    target = blocks[(slot - 1) // 8 * 8 - 288]
    source = parent["after"]["justified"]
    check(b["parent"] == parent["root"] and b["before"] == parent["after"], "wrong predecessor")
    voters = [vote["index"] for vote in b["votes"]]
    c = (slot, b["proposer_index"], blob(b["seed_mix"]), blob(parent["seed_mix"]), blob(b["root"]),
         blob(parent["root"]), source["epoch"], blob(source["root"]), blob(target["root"]))
    return c, voters


def controls(lab, blocks, size):
    cases = {}

    def refuse(name, error, method, *args):
        data = calldata(lab.artifacts[READER], method, *args)
        tx = {"from": lab.users[2], "to": lab.addresses[READER], "data": data, "gas": hex(16_000_000)}
        lab.rpc("eth_call", tx, "latest", expected_error=hx(keccak(error.encode())[:4]))
        cases[name] = error

    refuse("opening outside roster", "BadSigner()", "openingHead", size)
    c, voters = context(blocks, 313)
    other = next(i for i in range(size) if i not in voters)
    for name, altered in (
        ("duplicate", [voters[0], *voters[:-1]]),
        ("order", voters[::-1]),
        ("short", voters[1:]),
        ("wrong slot", sorted([other, *voters[1:]])),
        ("outside roster", [*voters[:-1], size]),
    ):
        refuse(name, "BadSigner()", "frame", c, altered)
    for name, pos, value in (("slot", 0, 321), ("proposer index", 1, size), ("same epoch seed", 3, bytes(32)),
                             ("future source", 6, c[0] // 8)):
        refuse(name, "BadContext()", "frame", (*c[:pos], value, *c[pos+1:]), voters)
    before = lab.call(READER, "frame", c, voters)
    refuse("wrong primary draw", "WrongDuty()", "frame", (c[0], (c[1] + 1) % size, *c[2:]), voters)
    for name, pos in (("root",4), ("parent",5), ("source",7), ("target",8)):
        modified = (*c[:pos], keccak(c[pos]), *c[pos+1:])
        after = lab.call(READER, "frame", modified, voters)
        check(before[:32] != after[:32] and before[32:] == after[32:], "unbound " + name)
        cases[name] = "different digest"
    c, voters = context(blocks, 312)
    missed = min(blocks[23]["duties"])
    refuse("different omission", "BadSigner()", "frame", c, [missed, *voters[1:]])
    refuse("new seed for carried votes", "BadSigner()", "frame", (*c[:3], c[2], *c[4:]), voters)
    refuse("old seed for proposer", "WrongDuty()", "frame", (*c[:2], c[3], *c[3:]), voters)
    return cases


def run(archive, old, new, profile, output, size):
    expected = pinned(profile, EXPECTED[size])
    blocks = pinned(archive / "suffix.json", expected["suffixSha256"])["blocks"]
    with chain() as rpc:
        lab = Lab(rpc, old)
        if size == 1000:
            from research.thousand_prefix import install as prefix
            prior = prefix(lab, archive)
        else:
            from research.many_prefix import install as prefix
            prior = prefix(lab, archive, size)
        lab.out = new
        result = install(lab, archive, size)
        result.update(profileSha256=EXPECTED[size], frames=[])
        print(result, flush=True)
        grant, pages = decode(["bytes32", "address[]"], lab.call(role(size), "descriptorTables"))
        check(result["manifest"] == expected["manifest"] and grant == blob(expected["grant"])
              and len(pages) == (size + 99) // 100, "wrong authenticated tables")
        for slot, row in zip(range(312, 321), expected["frames"], strict=True):
            c, voters = context(blocks, slot)
            check(row["slot"] == slot and row["sidecarCount"] == len(voters) + 1, "wrong frame")
            opening = blob(blocks[slot - 288]["opening"])
            for _ in range(slot // 8 - 35):
                opening = keccak(opening)
            check(lab.call(READER, "openingHead", c[1]) == opening, "different opening")
            sender = 1 + slot % 2
            result_bytes, logs = lab.push(READER, "frame", c, voters, seat=sender, preview=3-sender)
            weight = sum(prior["weights"][i] for i in voters)
            digest = blob(row["indexed32ForFrame"])
            check(not logs and result_bytes == digest + u(weight,32)
                  and digest == keccak(blob(row["indexedPreimage"], 64 + 96 * (len(voters) + 2))), "wrong output")
            result["frames"].append(dict(slot=slot, weight=weight, digest=hx(digest), receipt=lab.receipts[-1]))
        result["controls"] = controls(lab, blocks, size)
        with output.open("x", encoding="utf8") as f:
            json.dump(result, f, indent=2)
        print([r["receipt"]["gas"] for r in result["frames"]],len(result["controls"]))


if __name__ == "__main__":
    run(*map(Path,sys.argv[1:6]),int(sys.argv[6]))
