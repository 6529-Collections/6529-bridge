"""Encode the signed synthetic Validator duties for the local Solidity checks.

The export and enrollment come from one pinned experiment. This encoder
reconstructs each signed message. It does not verify a signature, establish
finality or authorize a new roster.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode

from reader.codec import array, blob, check, fields, parse, uint

from .shs_fixture import CONFIG, DAY, DOCUMENT, MANIFEST, OPENINGS, keys, tagged
from .shs_prefix import save
from .shs_transition import shs_message

DUTY = "(uint8,uint64,uint64,uint32,bytes32,bytes32,uint32,bytes,bytes)"
WIRE = [CONFIG, DAY + "[]", DUTY + "[]"]
SUFFIX = "892106e730185abaa0ef91647db43c2a716e3b10970abbb42959fa2d27041ea1"
SAMPLE = "2549f2f33bf3daf1e85ae616cab6f8ad7bd2dd7e631c05aecc81c68cf235f12e"
ROLES = ("vote", "proposal", "randao")


def vote_digest(network, roster, vote):
    """Read the 152 canonical ChainVote bytes with the original duty clock."""
    data = blob(vote["input"], 152)
    slot = uint(vote["slot"])
    source = uint(vote["source"]["epoch"])
    target = uint(vote["target"]["epoch"])
    head = blob(vote["head"])
    start = blob(vote["source"]["root"])
    end = blob(vote["target"]["root"])
    check(target == slot // 8 and source < target and roster == blob(vote["roster_root"]), "wrong vote")
    canonical = (
        slot.to_bytes(8, "big")
        + head
        + source.to_bytes(8, "big")
        + start
        + target.to_bytes(8, "big")
        + end
        + roster
    )
    check(data == canonical, "different vote bytes")
    return tagged(
        "6529.ChainVote.v1",
        ["bytes32", "uint64", "bytes32", "uint64", "bytes32", "uint64", "bytes32", "bytes32"],
        [network, slot, head, source, start, target, end, roster],
    )


def duty(row, role, slot, included, index, digest, grants, config_pin, grant_pin):
    fields(row, "role duty_slot inclusion_slot index key_id public leaf native_digest message signature")
    check(uint(role, 8) in (1, 2, 3), "unknown role")
    check(uint(row["role"], 8) == role and uint(row["index"], 32) == index < len(grants), "wrong duty")
    check(uint(row["duty_slot"]) == slot and uint(row["inclusion_slot"]) == included, "wrong slot")
    if role == 1:
        check(slot < included and included // 8 < slot // 8 + 2, "vote outside inclusion window")
    else:
        check(slot == included, "proposal or RANDAO outside duty slot")
    key_id, first, count, public = grants[index]
    check(key_id == blob(row["key_id"]) and public[role - 1] == blob(row["public"], 40), "wrong key")
    leaf = uint(row["leaf"], 32)
    check(slot - first == leaf < count, "wrong scheduled leaf")
    check(blob(row["native_digest"]) == digest, "wrong native digest")
    message = shs_message(config_pin, grant_pin, ROLES[role - 1], slot, key_id, leaf, digest)
    check(blob(row["message"], 40) == message, "wrong message")
    signature = blob(row["signature"], 2264)
    check(signature[:4] == leaf.to_bytes(4, "big"), "wrong physical leaf")
    return role, slot, included, index, key_id, digest, leaf, message, signature


def fixture(manifest, suffix):
    check(sha256(manifest).hexdigest() == DOCUMENT, "different frozen manifest")
    check(sha256(suffix).hexdigest() == SUFFIX, "different signed export")
    doc, export = parse(manifest), parse(suffix)
    config, day, _ = decode(OPENINGS, keys(doc))
    config_pin, grant_pin = blob(doc["config"]["pin"]), blob(doc["grant"]["pin"])
    check(export["synthetic"] is True and blob(export["manifest_pin"]) == MANIFEST, "different trial")
    args = (day[2], config_pin, grant_pin)
    rows = []
    for slot, block in enumerate(array(export["blocks"], 41, 41), start=config[3]):
        check(uint(block["slot"]) == slot and uint(block["epoch"]) == slot // 8, "wrong block")
        check(block["day"] == day[0] and blob(block["roster"]) == day[1], "wrong roster")
        index = uint(block["proposer_index"], 32)
        check(index < len(day[2]) and day[2][index][0] == blob(block["proposer_id"]), "wrong proposer")
        proposal = tagged(
            "6529.ChainProposal.v1", ["bytes32", "uint64", "bytes32"], [config[0], slot, blob(block["root"])]
        )
        randao = tagged("6529.ChainRandao.v1", ["bytes32", "uint64"], [config[0], slot // 8])
        rows.append(duty(block["proposal"], 2, slot, slot, index, proposal, *args))
        rows.append(duty(block["randao"], 3, slot, slot, index, randao, *args))
        for vote in array(block["votes"], 0, 1):
            digest = vote_digest(config[0], day[1], vote)
            rows.append(duty(vote["duty"], 1, uint(vote["slot"]), slot, uint(vote["index"], 32), digest, *args))
    check(len(rows) == export["signed"] == 111, "incomplete duty list")
    check(len({(row[0], row[3], row[6]) for row in rows}) == len(rows), "repeated leaf")
    rows.sort(key=lambda row: (row[1], row[0], row[3]))
    encoded = encode(WIRE, [config, [day], rows])
    check(sha256(encoded).hexdigest() == SAMPLE, "different public duty sample")
    return encoded


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("suffix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = fixture(args.manifest.read_bytes(), args.suffix.read_bytes())
    save(args.output, data)
    print(len(data), sha256(data).hexdigest())
