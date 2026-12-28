"""Check public native aggregate VoteItems on a fresh local Prague chain.

Duty slots 63..71 appear once in the dense Rule 1 scale histories. The EVM
uses the UnitRoster permutation. This harness checks byte-level agreement,
not block signatures, authenticated seeds, first inclusion or finality.
"""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import check, h, hx, raw, word
from . import scale_roster as roster
from .daily_cost import chain
from .shs_cost import Lab

NAME = "UnitVote"
VERIFIED = hx(keccak(b"Verified(bytes32,bytes32,bytes32,uint64)"))
DUTIES = range(63, 72)


@dataclass(frozen=True)
class Packet:
    slot: int
    seed: bytes
    item: bytes
    points: bytes
    affine: bytes
    digest: bytes
    participants: int


def packet(profile, row, seed_mix):
    """Rebuild the native wire and derive the ordered keys from the requested seed."""
    seed = raw(seed_mix) if isinstance(seed_mix, str) else seed_mix
    check(type(seed) is bytes and len(seed) == 32, "bad duty seed")
    check(len(row["votes"]) == 1 and row["rule"] == 1 and row["day"] == roster.DAY
          and raw(row["network"]) == profile.network, "expected one Rule 1 aggregate")
    vote, = row["votes"]
    slot = vote["slot"]
    check(slot in DUTIES and row["slot"] == slot + 1 and vote["day"] == roster.DAY
          and vote["targetEpoch"] == slot // 8 and 0 <= vote["sourceEpoch"] < slot // 8
          and raw(vote["rosterRoot"]) == profile.root, "wrong vote context")
    indices = roster.duty(profile, slot, seed)
    counts = vote["counts"]
    groups = (profile.size + 1599) // 1600
    mask = (1 << groups) - 1
    check(indices == vote["committeeIndices"] and len(counts) == len(indices)
          and vote["committees"] == mask and all(type(c) is int and 0 <= c < 65536 for c in counts),
          "wrong duty or count vector")
    base = (slot % 8) * groups
    boundaries = [profile.size * (base + j) // (8 * groups) for j in range(groups + 1)]
    for lo, hi in zip(boundaries, boundaries[1:]):
        check(any(counts[lo-boundaries[0]:hi-boundaries[0]]), "empty covered committee")
    keys = [profile.entries[i] for i in indices]
    signed = [i for i, c in zip(indices, counts, strict=True) if c]
    check(signed == vote["keyIndices"] and [profile.entries[i]["keyId"] for i in signed] == vote["keyIds"],
          "different participant ordering")
    head = raw(vote["head"])
    source, target = raw(vote["sourceRoot"]), raw(vote["targetRoot"])
    digest = h("ChainVote.v1", profile.network, slot, head, vote["sourceEpoch"], source,
               slot // 8, target, profile.root)
    item = (slot.to_bytes(8, "big") + head + vote["sourceEpoch"].to_bytes(8, "big") + source
            + (slot // 8).to_bytes(8, "big") + target + profile.root + mask.to_bytes(2, "big")
            + len(counts).to_bytes(4, "big") + b"".join(n.to_bytes(2, "big") for n in counts)
            + raw(vote["signature"], 96))
    check(item == raw(vote["encoded"], len(item)) and digest == raw(vote["digest"]), "different signed item")
    points = b"".join(raw(e["pubkey"], 48) + raw(e["uncompressed"], 96) for e in keys)
    return Packet(slot, seed, item, points, raw(vote["uncompressed"], 192), digest, len(signed))


def deploy(lab):
    address = lab.addresses[roster.NAME]
    lab.push(NAME, "constructor", address)
    check(lab.call(NAME, "roster") == raw(address, 20).rjust(32, b"\0"), "different roster address")
    return lab.addresses[NAME]


def submit(lab, profile, row, seed_mix):
    """Continue from the exact cached prefix and return the total only after verification."""
    ballot = packet(profile, row, seed_mix)
    seed, item = ballot.seed, ballot.item
    count = len(ballot.points) // 144
    offset, done = decode(["uint32", "bool"], lab.call(NAME, "progress", seed, item))
    check(offset == count or (offset < count and offset % roster.SLICE == 0), "different cached prefix")
    if not done:
        for pos in range(offset, count, roster.SLICE):
            end = min(count, pos + roster.SLICE)
            seat = 1 + (ballot.slot + pos // roster.SLICE) % 2
            answer, logs = lab.push(NAME, "prepare", seed, item, pos, ballot.points[144*pos:144*end],
                                    seat=seat, preview=3-seat)
            check(answer == word(end) and not logs, "different partial result")
            lab.receipts[-1].update(slot=ballot.slot, offset=pos, keys=end-pos, itemBytes=len(item))
        seat = 1 + (ballot.slot + (count + roster.SLICE - 1) // roster.SLICE) % 2
        answer, logs = lab.push(NAME, "verify", seed, item, ballot.affine, seat=seat, preview=3-seat)
        check(answer == word(ballot.participants) and len(logs) == 1, "different aggregate result")
        event, = logs
        check(event["address"] == lab.addresses[NAME]
              and event["topics"] == [VERIFIED, hx(seed), hx(keccak(item)), hx(ballot.digest)]
              and event["data"] == hx(answer), "different verified event")
        lab.receipts[-1].update(slot=ballot.slot, participants=ballot.participants,
                                digest=hx(ballot.digest), itemHash=hx(keccak(item)), itemBytes=len(item))
    check(lab.call(NAME, "checked", seed, item) == word(ballot.participants), "different cached vote")
    return ballot.participants


def verify(lab, profile, rows):
    """Verify the nine observed ballots. The two roster draws must already be prepared."""
    def read(height):
        if isinstance(rows, (Path, str)):
            return roster.read(Path(rows) / f"{height}.json")
        return rows[height]

    counts = {}
    duty = read(63)
    for slot in DUTIES:
        row = read(slot + 1)
        check(duty["slot"] == slot and row["slot"] == slot + 1, "expected consecutive slots")
        counts[slot] = submit(lab, profile, row, raw(duty["seedMix"]))
        missing = [i for i, c in enumerate(row["votes"][0]["counts"]) if c == 0]
        check(missing == ([0] if slot == 65 else []), "different native omission")
        duty = row
    check(sum(counts[s] for s in range(64, 72)) == profile.size - 1, "wrong distinct epoch coverage")
    return counts


def benchmark(directory, artifacts):
    profile = roster.load(directory)
    mixes, _ = roster.validate(profile, directory)
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        roster.deploy(lab, profile)
        for epoch in (7, 8):
            roster.prepare(lab, profile, epoch, mixes[epoch])
        deploy(lab)
        counts = verify(lab, profile, directory)
        voting = [b for b in lab.receipts if b["action"] in ("UnitVote.prepare", "UnitVote.verify")]
        return dict(size=profile.size, root=hx(profile.root), participants=counts,
                    voteGas=sum(b["gas"] for b in voting), voteBytes=sum(b["size"] for b in voting),
                    peakGas=max(b["gas"] for b in lab.receipts), receipts=lab.receipts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path)
    parser.add_argument("artifacts", type=Path)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.rows, args.artifacts), indent=2))
