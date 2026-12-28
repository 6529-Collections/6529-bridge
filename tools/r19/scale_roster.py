"""Measure a Rule 1 unit roster and its duty cache in a fresh local Prague chain.

Run from the repository root with Python 3.10+ and the bridge dependencies.

    forge build test/r19/scale/UnitRoster.sol --offline -j 2 --out OUT --cache-path CACHE
    forge test --match-path test/r19/scale/UnitRoster.t.sol --offline -j 2 --out OUT --cache-path CACHE
    python -B -m unittest tools.r19.scale_roster_test
    python -B -m tools.r19.scale_roster ROWS OUT

ROWS is a closed public synthetic native export with profile.json, rosters.json
and signed rows 1.json through 72.json. --height chooses another positive bound.
This CLI has no RPC option, wallet or external signing. The fresh local Prague
chain records standalone gas receipts for the constructor, every 512-key
append, and one preparation per observed epoch. It compares the ordered slices
and index hashes in all eight slots of every observed epoch to Python draws.
Native row comparisons cover only the supplied heights and their vote duties.

For local integration use load(ROWS), validate(profile, ROWS), deploy(lab,
profile) and prepare(lab, profile, epoch, seed_mix). Use populate instead of
deploy when the Lab already has a new, empty UnitRoster. indices returns
packed big-endian uint16 positions. duty returns a list of positions. Both
take (profile, slot, seed_mix). Slot zero has no vote duty.

The native source remains responsible for the signed history, roster
eligibility and key possession. The consumer must authenticate the network,
roster root, size and seed mix before using any cache entry. Anyone can
prepare an arbitrary seed. No cache entry establishes consensus finality.
"""

import argparse
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import check, h, hx, raw, word
from .daily_cost import chain
from .shs_cost import Lab

NAME = "UnitRoster"
PAGE = 512
SLICE = 200
DAY = 20746
LIMIT = 13796


def read(path):
    return json.loads(path.read_bytes())


@dataclass
class Profile:
    network: bytes
    root: bytes
    roster: dict
    packed: bytes
    levels: list

    @property
    def size(self):
        return len(self.entries)

    @property
    def entries(self):
        return self.roster["entries"]

    def pages(self):
        for offset in range(0, self.size, PAGE):
            i = offset // PAGE
            proof = bytearray()
            for level in self.levels[9:-1]:
                if i ^ 1 < len(level):
                    proof += level[i ^ 1][0]
                i //= 2
            yield offset, self.packed[73*offset:73*(offset+PAGE)], bytes(proof)


def tree(entries):
    check(0 < len(entries) <= LIMIT, "unsupported key count")
    nodes, packed, previous = [], bytearray(), None
    for entry in entries:
        key, account = raw(entry["keyId"]), raw(entry["account"])
        check(entry["weight"] == 1 and entry["first"] is False and entry["active"] is True, "not an active unit entry")
        check(previous is None or previous < key, "wrong key order")
        previous = key
        packed += key + account + (1).to_bytes(8, "big") + b"\x02"
        nodes.append((h("ChainRosterLeaf.v1", key, account, 1, 0, 1), 1))
    levels = [nodes]
    while len(nodes) > 1:
        layer = []
        for i in range(0, len(nodes), 2):
            if i+1 == len(nodes):
                layer.append(nodes[i])
            else:
                a, b = nodes[i], nodes[i+1]
                layer.append((h("MerkleSumNode.v1", *a, *b), a[1]+b[1]))
        nodes = layer
        levels.append(nodes)
    top, n = nodes[0]
    root = h("ChainRosterRoot.v1", DAY, n, top, n, n, 0)
    return root, bytes(packed), levels


def genesis(meta):
    """Check the metadata and unit profile before any duty assertions."""
    roster = meta["firstRoster"]
    check(roster["day"] == DAY, "wrong roster day")
    entries = roster["entries"]
    n = len(entries)
    check((roster["w"], roster["x"], roster["f"]) == (n,n,0), "wrong native totals")
    for e in entries:
        check(h("KeyId.v1", 4, keccak(raw(e["pubkey"], 48))) == raw(e["keyId"]), "wrong public key id")
    root, packed, levels = tree(entries)
    check(raw(roster["top"]) == levels[-1][0][0] and raw(roster["root"]) == root, "different LT-sum tree")
    first = meta["schedule"][0]
    check(first["version"] == 1 and first["slotMs"] == 30000 and first["slotsPerEpoch"] == 8
          and first["committeeCap"] == 200 and first["maxCommitteesPerSlot"] == 16, "wrong native profile")
    anchor = raw(meta["anchorState"],576)
    check(anchor[32:64] == raw(meta["network"]) and anchor[384:416] == root
          and keccak(anchor) == raw(meta["anchorCommitment"]), "different genesis commitment")
    return Profile(raw(meta["network"]), root, roster, packed, levels)


def load(rows):
    rows = Path(rows)
    profile = genesis(read(rows/"profile.json"))
    roster, = [r for r in read(rows/"rosters.json") if r["day"] == DAY]
    check(roster == profile.roster, "different roster export")
    return profile


def _mix(value):
    return raw(value) if isinstance(value, str) else value


@lru_cache(maxsize=32)
def permutation(network, n, epoch, seed_mix):
    check(len(network) == len(seed_mix) == 32 and 0 < n <= LIMIT and 0 <= epoch < 360, "outside profile")
    seed = h("ChainCommittees.v1", network, epoch, seed_mix)
    order = list(range(n))
    for i in range(n-1, 0, -1):
        m = n-1-i
        if m % 4 == 0:
            chunk = h("ChainShuffle.v1", seed, m//4)
        j = int.from_bytes(chunk[(m%4)*8:(m%4+1)*8], "big") % (i+1)
        order[i], order[j] = order[j], order[i]
    return tuple(order)


def duty(profile, slot, mix, *, covered=None):
    n = profile.size
    epoch, i = divmod(slot, 8)
    order = permutation(profile.network, n, epoch, _mix(mix))
    if slot == 0:
        return []
    # Mirror native committee subdivision, independently of Solidity's
    # equivalent whole-slot endpoints.
    k = min(16, (n+1599)//1600)
    check(covered is None or 0 < covered < (1 << k), "invalid native committee mask")
    result = []
    for q in range(i*k, (i+1)*k):
        if covered is None or (covered >> (q % k)) & 1:
            result.extend(order[n*q//(8*k):n*(q+1)//(8*k)])
    return result


def indices(profile, slot, mix):
    return b"".join(i.to_bytes(2, "big") for i in duty(profile, slot, mix))


def deploy(lab, profile):
    lab.push(NAME, "constructor", profile.network, profile.root, profile.size)
    return populate(lab, profile)


def populate(lab, profile):
    """Fill a fresh UnitRoster already registered in this local Lab."""
    check(lab.call(NAME, "next") == word(0), "expected a fresh empty roster")
    for method, expected in (("network", profile.network), ("root", profile.root), ("size", word(profile.size))):
        check(lab.call(NAME, method) == expected, "different " + method)
    for offset, packed, path in profile.pages():
        lab.push(NAME, "append", offset, packed, path, seat=1+(offset//PAGE)%2)
        check(lab.call(NAME, "next") == word(offset + len(packed)//73), "wrong scan position")
    check(lab.call(NAME, "complete") == word(1), "incomplete roster")
    for offset in range(0, profile.size, PAGE):
        for index in (offset,min(offset+PAGE,profile.size)-1):
            check(lab.call(NAME,"key",index) == raw(profile.entries[index]["keyId"]), "different page endpoint")
    return lab.addresses[NAME]


def prepare(lab, profile, epoch, mix):
    mix = _mix(mix)
    lab.push(NAME, "prepare", epoch, mix, seat=1+epoch%2)
    check(lab.call(NAME,"prepared",epoch,mix) == word(1), "missing cache")
    for slot in range(max(1,epoch*8), (epoch+1)*8):
        seats = duty(profile, slot, mix)
        if not seats:
            continue
        check(lab.call(NAME,"indices",slot,mix) == keccak(indices(profile,slot,mix)), "wrong duty indices")
        for offset in range(0,len(seats),SLICE):
            ids = b"".join(raw(profile.entries[i]["keyId"]) for i in seats[offset:offset+SLICE])
            check(lab.call(NAME,"slice",slot,mix,offset) == keccak(ids), "wrong ordered identifiers")
    return lab.receipts[-1]


def validate(profile, directory, height=72):
    mixes = {}
    proposers = {}
    meta = read(Path(directory)/"profile.json")
    last, previous, mix_after = 0, meta["anchorRoot"], raw(meta["anchorMix"])
    fixed = {}
    for i in range(1,height+1):
        b = read(Path(directory)/f"{i}.json")
        slot, mix = b["slot"],raw(b["seedMix"])
        epoch = slot//8
        check(b["height"] == i and b["day"] == DAY and b["epoch"] == epoch and b["rule"] == 1
              and raw(b["network"]) == profile.network and raw(b["state"],576)[384:416] == profile.root,
              "different native profile")
        check(last < slot < 2880 and b["parent"] == previous, "disconnected native history")
        for entering in range(last//8 + 1, epoch+1):
            fixed[entering-1] = mix_after
        check(mix == fixed.get(epoch-2,raw(meta["anchorMix"])) and mixes.setdefault(epoch,mix) == mix,
              "conflicting epoch seed")
        mix_after = h("ChainRandaoMix.v1",mix_after,keccak(raw(b["randaoReveal"],96)))
        check(mix_after == raw(b["randaoMix"]), "different RANDAO mix")
        previous, last = b["root"], slot
        check(h("ChainCommittees.v1",profile.network,epoch,mix) == raw(b["committeeSeed"])
              and duty(profile,slot,mix) == b["due"], f"different native committees at slot {slot}")
        index = int.from_bytes(h("ChainProposer.v1",profile.network,slot,mix),"big") % profile.size
        check(profile.entries[index]["keyId"] == b["proposer"], f"different native proposer at slot {slot}")
        proposers[index] = raw(b["proposer"])
        for vote in b["votes"]:
            vs = vote["slot"]
            check(0 < vs < slot and vs//8 in mixes and raw(vote["rosterRoot"]) == profile.root, "wrong duty epoch")
            members = duty(profile, vs, mixes[vs//8], covered=vote["committees"])
            check(members == vote["committeeIndices"], "different vote committee")
            voters = [k for k,c in zip(members, vote["counts"], strict=True) if c]
            check(voters == vote["keyIndices"] and vote["keyIds"] == [profile.entries[k]["keyId"] for k in voters],
                  "different positive-count signers")
    return mixes, proposers


def benchmark(directory, artifacts, height=72):
    profile = load(directory)
    mixes, proposers = validate(profile, directory, height)
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        address = deploy(lab,profile)
        for index, expected in proposers.items():
            check(lab.call(NAME,"key",index) == expected, "wrong proposer lookup")
        for epoch, mix in mixes.items():
            prepare(lab,profile,epoch,mix)
        return dict(size=profile.size,root=hx(profile.root),network=hx(profile.network),address=address,
                    heights=height,epochs=list(mixes),peakGas=max(r["gas"] for r in lab.receipts),
                    receipts=lab.receipts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows",type=Path)
    parser.add_argument("artifacts",type=Path)
    parser.add_argument("--height",type=int,default=72)
    args = parser.parse_args()
    check(0 < args.height < 2880, "wrong height")
    print(json.dumps(benchmark(args.rows,args.artifacts,args.height), indent=2))


if __name__ == "__main__":
    main()
