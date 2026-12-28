"""Bind native daily vote exports to separate scheduled test signatures.

Offline only. The local Validator must authenticate the enrollment and the
first certificate. The companion EVM test checks every native aggregate.
"""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from . import daily_wallet
from .certified_standing import FEED
from .daily_sync import DAY, fields
from .sepolia import ROOT, raw
from .sync_signer import reference

FIRST = 20749
COUNT = 8
DOMAIN = keccak(b"6529.Local.HybridDaily.leanXMSS.160.v1")
START = "(bytes32,bytes32,bytes32,bytes32,bytes32[6],bytes[6])"
VOTE = "(bytes,bytes,bytes,bytes,bytes)"
STEP = f"({DAY},{daily_wallet.HEADER},{VOTE},address,{daily_wallet.OPENING})"
TYPES = [START, STEP + "[8]"]
FIXTURE = ROOT / "fixtures/r19/native-daily.abi"


def pin(start):
    network, prior, rule, group, ids, keys = start
    check(all(any(v) and len(v) == 32 for v in (network, prior, rule, group)), "incomplete start")
    check(len(ids) == len(set(ids)) == 6 and all(map(any, ids))
          and list(ids) == sorted(ids), "wrong seat order")
    check(len(keys) == len(set(keys)) == 6 and all(len(k) == 40 and any(k) for k in keys), "wrong trial keys")
    return keccak(encode(["uint64", START], [FIRST, start]))


def native(certificate, sample):
    """Consume verified exports only. Check encoding matches the selected profile."""
    network, ids, day = fields(sample)
    check(certificate["network"] == sample["network"] and certificate["sourceClass"] == 2, "source profile")
    for field in ("day", "root", "roster", "basis", "total", "walletRoot", "block", "boundary", "cutoff", "tdh"):
        check(certificate[field] == sample[field], "different native " + field)
    digest = keccak(encode(["bytes32", "bytes32", "uint32", "bytes32", "uint8"],
                           [keccak(b"6529.TdhVote.v1"), network, day[0], day[1], 2]))
    check(raw(certificate["digest"]) == digest, "different native message")
    members = sorted(certificate["entries"], key=lambda e: sha256(raw(e["keyId"])).digest())
    check(len(members) == len(ids) == len(set(ids)) == 6, "wrong voter count")
    for member, fingerprint, weight in zip(members, ids, day[10], strict=True):
        pk = raw(member["pubkey"])
        kid = keccak(encode(["bytes32", "uint8", "bytes32"], [keccak(b"6529.KeyId.v1"), 4, keccak(pk)]))
        check(len(pk) == 48 and len(raw(member["uncompressed"])) == 96 and raw(member["keyId"]) == kid
              and sha256(kid).digest() == fingerprint and member["weight"] == weight > 0, "changed voter")
    check(sum(day[10]) == day[9] and len(raw(certificate["aggregate"])) == 96
          and len(raw(certificate["uncompressed"])) == 192, "bad native evidence")
    return (network, ids, day, b"".join(raw(e["pubkey"]) for e in members),
            b"".join(raw(e["uncompressed"]) for e in members))


def initialize(certificate, sample, keys):
    network, ids, day, public, _ = native(certificate, sample)
    check(day[0] == FIRST - 1, "wrong starting day")
    start = network, day[1], raw(certificate["tdhRuleId"]), keccak(public), ids, tuple(keys)
    pin(start)
    return start


def message(start, previous, day):
    check(day[3] == previous and FIRST <= day[0] < FIRST + COUNT and day[6] == day[0] * 86400,
          "outside scheduled history")
    digest = keccak(encode(["bytes32", "uint256", "address", "bytes32", "bytes32", "bytes32"],
                           [DOMAIN, 31337, FEED, pin(start), previous, keccak(encode([DAY], [day]))]))
    return day[0].to_bytes(8, "big") + digest


def prepare(start, previous, expected, certificate, sample, opening):
    """Produce a signable message only after matching the header, wallet and roster."""
    network, ids, day, public, points = native(certificate, sample)
    check(day[0] == expected and network == start[0] and ids == start[4] and keccak(public) == start[3],
          "roster or sequence change")
    for field in ("network", "day", "root", "boundary", "walletRoot", "tdhRuleId", "cutoff", "block",
                  "cutoffTime", "walletCount", "identityCount", "tdh", "tokenRoot", "tokenCount"):
        check(opening[field] == certificate[field], "wrong wallet source")
    header, wallet, proof = daily_wallet.verify(opening)
    check(header[0] == start[2], "changed daily rule")
    vote = public, points, raw(certificate["aggregate"]), raw(certificate["uncompressed"])
    return message(start, previous, day), (day, header, vote, wallet, proof)


def verify(xmss, data, expected):
    """Check the supplemental signatures. Run NativeDaily.t.sol for the other checks."""
    start, steps = decode(TYPES, data)
    check(pin(start) == expected and encode(TYPES, [start, steps]) == data, "different anchor or encoding")
    previous = start[1]
    for i, (day, header, vote, wallet, proof) in enumerate(steps):
        msg = message(start, previous, day)
        check(day[0] == FIRST + i and header[0] == start[2] and keccak(vote[0]) == start[3], "wrong day")
        check(len(vote[4]) == 6 * 2264, "incomplete day")
        for seat, key in enumerate(start[5]):
            sig = vote[4][seat * 2264:(seat + 1) * 2264]
            check(int.from_bytes(sig[:4], "big") == i and xmss.verify(key, msg, sig), "incorrect daily share")
        previous = day[1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("signer", type=Path, help="Pinned evm/xmss.py")
    parser.add_argument("anchor", help="Starting pin recorded before the first vote")
    args = parser.parse_args()
    verify(reference(args.signer), FIXTURE.read_bytes(), raw(args.anchor))
    print("48 supplemental shares checked. Check the native votes and wallet openings separately.")
