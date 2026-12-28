"""Replay the supplemental certificate fixture, with a separately pinned schedule."""

import argparse
from pathlib import Path

from eth_abi import encode, decode
from eth_hash.auto import keccak

from reader.codec import check
from . import daily_lane as lane
from .sepolia import raw
from .sync_signer import reference

FIRST = 20746
TYPES = ["bytes32", "bytes32", "bytes32[6]", "bytes[6]", "bytes[6]", lane.DAY + "[16]",
         "uint8[16]", "bytes[16]", "bytes[16]"]


def schedule(network, parent, ids, initial, days):
    hashes = tuple(keccak(encode([lane.DAY], [d])) for d in days)
    return keccak(encode(["bytes32", "bytes32", "bytes32[6]", "bytes32", "bytes32[16]"],
                         [network, parent, ids, initial, hashes]))


def verify(xmss, data, expected, first_term):
    """The caller authenticates day inputs and initial public keys outside this verifier."""
    check(type(data) is bytes and 0 < len(data) <= 240000, "wrong fixture size")
    entries = decode(TYPES, data)
    check(encode(TYPES, entries) == data, "noncanonical fixture")
    network, parent, ids, first, second, days, masks, shares, records = entries
    check(lane.enrollment(network, FIRST, ids, first) == first_term, "untrusted first keys")
    check(schedule(network, parent, ids, first_term, days) == expected, "different day schedule")
    check(len(set(first + second)) == 12, "reused public key")
    renewal = lane.enrollment(network, FIRST + lane.TERM, ids, second)
    cursor = lane.start(network, ids, FIRST, parent, first_term)
    accepted = []
    for i, (day, mask, votes, record) in enumerate(zip(days, masks, shares, records, strict=True)):
        next_root = renewal if i == lane.TERM - 1 else lane.ZERO
        keys = first if i < lane.TERM else second
        cursor, confirmed, _ = lane.accept(xmss, cursor, (network, ids, day), keys, next_root, mask, votes)
        check(confirmed.encode() == record, "different retained record")
        accepted.append(confirmed)
    check(cursor.term == lane.ZERO and len(cursor.retired_keys) == 12, "term still open")
    return tuple(accepted)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("pin", type=raw)
    parser.add_argument("enrollment", type=raw)
    parser.add_argument("--reference", type=Path, required=True)
    args = parser.parse_args()
    results = verify(reference(args.reference), args.fixture.read_bytes(), args.pin, args.enrollment)
    print(len(results), "days,", sum(r.voters.bit_count() for r in results), "signatures,",
          sum(r.length for r in results), "object bytes,", sum(len(r.encode()) for r in results),
          "retained bytes, two terms closed")
