"""Offline leanXMSS comparison on exactly the three checked R19 records."""

import argparse
from contextlib import ExitStack
from pathlib import Path
import tempfile

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from .certified_standing import APP, FEED, FIXTURE, HISTORY
from .hash_checkpoint import bound_message, registry
from .sepolia import ROOT, raw
from .stream import follow
from .sync_signer import TrialSigner, reference

# All six fixture seats have equal active weight on both days. Their order is fixed.
SEATS = raw("54e877eaa0b7bf4a2953862d6d112007700071daf6cae5267ca300c8c0317d1f")
DOMAIN = keccak(b"6529.R19.Local.CertifiedStanding.leanXMSS.160.v1")
START_EPOCH = 218
CHECKPOINTS = [(4, 444, 5), (12, 468, 0), (16, 478, 3)]
PUBLIC = ROOT / "fixtures/r19/synchronized.abi"
TYPES = ["bytes32[6]", "bytes[6]", "(uint8,bytes)[3]"]


def registration(ids, keys):
    check(len(set(ids)) == len(set(keys)) == len(keys) == len(ids) == 6, "six unique seats")
    check(all(len(k) == 40 and any(k) for k in keys), "wrong trial key")
    check(keccak(encode(["bytes32[6]", "uint64[6]"], [ids, [90000] * 6])) == SEATS, "wrong seats")
    return keccak(encode(["bytes32", "bytes[6]"], [SEATS, keys]))


def inputs(source, records):
    roots, steps = decode(["bytes32[47]", "(uint64,address,bytes)[]"], FIXTURE.read_bytes())
    check(len(steps) == 18 and keccak(b"".join(roots)) == HISTORY, "wrong history")
    duties = []
    expected = None
    for index, slot, skip in CHECKPOINTS:
        row, tip = [follow(source, n, 1) for n in (slot - 8, slot)]
        day = follow(source, (slot - 8) // 24 * 24, 1)["roster"]
        record = (records / (str(row["height"]) + ".bin")).read_bytes()
        target, payload = steps[index][1:]
        root, state, shares = decode(
            ["bytes32", "bytes32[18]", "(bytes32[6],bytes32[6],uint8,bytes)"], payload[4:])
        check(raw(target) == APP and roots[slot - 440] == root == raw(row["root"])
              and b"".join(state) == raw(row["state"]), "different replay")
        ids = tuple(registry(day["entries"], shares[1]))
        check(ids == shares[0] and (expected is None or ids == expected), "unexpected roster change")
        mask = 63 ^ (1 << skip)
        check(shares[2] == mask, "different participation")
        expected = ids
        duties.append((record, row, tip, day, mask))
    return expected, duties


def messages(duties, pin):
    for record, row, tip, day, mask in duties:
        digest = bound_message(record, row, tip, day, DOMAIN, 31337, FEED, APP, registry_root=pin)
        epoch = int.from_bytes(record[:8], "big")
        leaf = epoch - START_EPOCH
        check(0 <= leaf < 32, "outside assigned window")
        yield leaf, record[:8] + digest, mask


def generate(xmss, ids, duties):
    with tempfile.TemporaryDirectory() as directory, ExitStack() as cleanup:
        keys, signers = [], []
        for seat in range(6):
            signer = TrialSigner(xmss, 0, 31, Path(directory) / str(seat))
            cleanup.callback(signer.close)
            keys.append(signer.public_key)
            signers.append(signer)
        pin = registration(ids, keys)
        shares = []
        for leaf, message, mask in messages(duties, pin):
            parts = [s.sign(leaf, message) for i, s in enumerate(signers) if mask & (1 << i)]
            shares.append((mask, b"".join(parts)))
        return encode(TYPES, [ids, keys, shares])


def verify(xmss, ids, duties, data):
    seats, keys, shares = decode(TYPES, data)
    check(seats == ids and encode(TYPES, [seats, keys, shares]) == data, "unexpected encoding")
    pin = registration(ids, keys)
    for (mask, sigs), (leaf, msg, want) in zip(shares, messages(duties, pin), strict=True):
        check(mask == want and len(sigs) == 5 * 2264, "wrong quorum")
        pos = 0
        for i, key in enumerate(keys):
            if mask & (1 << i):
                sig = sigs[pos:pos + 2264]
                check(sig[:4] == leaf.to_bytes(4, "big") and xmss.verify(key, msg, sig), "bad trial share")
                pos += 2264
    return pin


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("signer", type=Path, help="Pinned upstream evm/xmss.py with LF line endings")
    parser.add_argument("source", type=Path)
    parser.add_argument("records", type=Path)
    parser.add_argument("--create", type=Path, help="Generate fresh disposable keys and write a new public fixture")
    args = parser.parse_args()
    module = reference(args.signer)
    ids, duties = inputs(args.source, args.records)
    data = generate(module, ids, duties) if args.create else PUBLIC.read_bytes()
    pin = verify(module, ids, duties, data)
    if args.create:
        with args.create.open("xb") as f:
            f.write(data)
    print("15 synchronized shares verified at leaves 0, 12 and 17. Registry", pin.hex())
