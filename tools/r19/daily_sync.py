"""Verify the local six-day daily signature rehearsal with a pinned reference."""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from .certified_standing import FEED
from .sepolia import ROOT, raw
from .sync_signer import reference

DAY = "(uint64,bytes32,bytes32,bytes32,bytes32,bytes32,uint64,uint64,uint64,uint64,uint64[6])"
TYPES = ["bytes32", "bytes32[6]", "bytes[6]", "bytes[6]", DAY + "[6]", "bytes[6]", "bytes"]
DAILY = keccak(b"6529.Local.Daily.leanXMSS.160.v1")
RENEW = keccak(b"6529.Local.Renew.leanXMSS.160.v1")
FIRST = 20745
FIXTURE = ROOT / "fixtures/r19/daily-synchronized.abi"


def fields(sample):
    """Only public synthetic daily certificate fields, in signer-fingerprint order."""
    ids = tuple(raw(k) for k, _ in sample["seats"])
    weights = tuple(w for _, w in sample["seats"])
    day = (sample["day"], raw(sample["root"]), raw(sample["roster"]), raw(sample["basis"]),
           raw(sample["walletRoot"]), raw(sample["block"]), sample["boundary"], sample["cutoff"],
           sample["tdh"], sample["total"], weights)
    return raw(sample["network"]), ids, day


def match_export(sample, roster, results):
    """Match an already verified six-seat Validator roster to the test signers.

    Callers must obtain results from their own Validator verify cert --full
    checks on this certificate and roster. JSON from a peer cannot replace them.
    """
    _, ids, day = fields(sample)
    check(len(results) == 6, "expected six local checks")
    for result in results:
        check(result["valid"] is True and result["complete"] is True and result["level"] == "STRONG"
              and not result["unchecked"] and not result["grants_left_out"] and result["flags"] == ["FINAL"]
              and result["cycle_day"] == day[0] and raw(result["cycle_root"]) == day[1]
              and raw(result["roster_root"]) == day[2] and result["signing_accounts"] == 6
              and day[9] == result["signed_weight"] == result["w"], "different daily certificate")
        checks = result["full"]
        check({"root", "weight basis", "networkTDH", "roster"} <= {c["check"] for c in checks}
              and all(c["ok"] is True for c in checks), "incomplete local verification")
    # protocol::messages::Roster CE v1. Check identifiers and weights only.
    check(len(roster) == 44 + 6 * 152 and roster[:4] == bytes.fromhex("53070001")
          and roster[4:8] == day[0].to_bytes(4, "big") and roster[8:40] == day[3]
          and roster[40:44] == (6).to_bytes(4, "big"), "different roster")
    seats = sorted((sha256(roster[i:i + 32]).digest(), int.from_bytes(roster[i + 112:i + 120], "big"))
                   for i in range(44, len(roster), 152))
    check(len(set(ids)) == 6 and seats == list(zip(ids, day[10], strict=True)), "different voter weights")


def day_hash(day):
    check(FIRST <= day[0] < FIRST + 6 and all(map(any, day[1:6])), "invalid day")
    check(day[6] == day[0] * 86400 and day[7] > 0 and day[8] > 0, "invalid boundary")
    check(all(type(w) is int and w > 0 for w in day[10]) and sum(day[10]) == day[9], "bad weights")
    return keccak(encode([DAY], [day]))


def key_pin(network, ids, first, keys):
    check(any(network) and len(ids) == len(set(ids)) == 6 and tuple(sorted(ids)) == tuple(ids)
          and all(map(any, ids)), "wrong network or seats")
    check(first in (FIRST, FIRST + 3) and len(set(keys)) == len(keys) == 6
          and all(len(k) == 40 and any(k) for k in keys), "wrong key set")
    return keccak(encode(["bytes32", "bytes32[6]", "uint64", "bytes[6]"], [network, ids, first, keys]))


def message(day, network, pin, previous, value, *, renew=False):
    check((day == FIRST + 2) if renew else (FIRST <= day < FIRST + 6), "wrong duty")
    body = encode(["bytes32", "uint256", "address"] + ["bytes32"] * 4,
                  [RENEW if renew else DAILY, 31337, FEED, network, pin, previous, value])
    return day.to_bytes(8, "big") + keccak(body)


def verify(xmss, data, expected):
    network, ids, first, second, days, shares, renewal = decode(TYPES, data)
    check(data == encode(TYPES, [network, ids, first, second, days, shares, renewal]), "wrong encoding")
    check(len(set(first + second)) == 12, "reused keys")
    hashes = tuple(map(day_hash, days))
    anchor = keccak(encode(["bytes32", "bytes32[6]", "bytes[6]", "bytes32[6]"], [network, ids, first, hashes]))
    check(anchor == expected, "different starting evidence")
    pins = [key_pin(network, ids, FIRST + i * 3, k) for i, k in enumerate((first, second))]

    def verify_all(keys, msg, leaf, signatures):
        check(len(signatures) == 2264 * len(keys), "wrong number of signatures")
        for i, key in enumerate(keys):
            sig = signatures[i * 2264:(i + 1) * 2264]
            check(int.from_bytes(sig[:4], "big") == leaf and xmss.verify(key, msg, sig), "wrong daily signature")

    previous = bytes(32)
    for i, day in enumerate(days):
        check(day[0] == FIRST + i, "wrong day order")
        msg = message(day[0], network, pins[i // 3], previous, hashes[i])
        verify_all(first if i < 3 else second, msg, i % 3, shares[i])
        previous = hashes[i]
        if i == 2:
            msg = message(day[0], network, pins[0], previous, pins[1], renew=True)
            verify_all(first, msg, 3, renewal)
    return days


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("signer", type=Path, help="Local copy of pinned upstream evm/xmss.py")
    parser.add_argument("anchor", help="Independent 32-byte fixture pin in hex")
    args = parser.parse_args()
    days = verify(reference(args.signer), FIXTURE.read_bytes(), raw(args.anchor))
    for d in days:
        total, weights = d[9], d[10]
        print(d[0], "weight", total, "without largest", total - max(weights), "required", (2 * total) // 3 + 1)
    print("Checked 36 daily signatures and 6 separate renewals")
