"""Encode a six-day wallet opening fixture from the native synthetic replay."""

import argparse
from pathlib import Path

from eth_abi import encode

from reader.codec import array, blob, check, node, parse, tagged, uint, word
from .sepolia import ROOT

HEADER = "(bytes32,uint64,uint32,uint32,bytes32,uint32)"
OPENING = "((bytes32,uint64,uint64,uint8),uint32,bytes32[])"
TYPES = ["address", HEADER + "[6]", OPENING + "[6]"]
FIXTURE = ROOT / "fixtures/r19/daily-wallet.abi"


def header(sample):
    return (blob(sample["tdhRuleId"]), uint(sample["cutoffTime"]), uint(sample["walletCount"], 32),
            uint(sample["identityCount"], 32), blob(sample["tokenRoot"]), uint(sample["tokenCount"], 32))


def opening(sample):
    item = sample["standing"]
    standing = (blob(item["cid"]), uint(item["identityTDH"]), uint(item["walletTDH"]), uint(item["walletCount"], 8))
    return standing, uint(sample["index"], 32), tuple(blob(s) for s in array(sample["siblings"], 0, 32))


def fields(sample):
    """Arguments after the accepted day in DailyWallet.atLatest."""
    return header(sample), blob(sample["wallet"], 20), opening(sample)


def wallet_root(wallet, proof, count):
    standing, index, path = proof
    check(standing[3] > 0 and index < count, "invalid wallet position")
    leaf = tagged("6529.TdhWalletLeaf.v1", encode(["address", "(bytes32,uint64,uint64,uint8)"], [wallet, standing]))
    size, used = count, 0
    while size > 1:
        if (index ^ 1) < size:
            check(used < len(path), "truncated path")
            leaf = node(path[used], leaf) if index & 1 else node(leaf, path[used])
            used += 1
        index, size = index // 2, (size + 1) // 2
    check(used == len(path), "wrong wallet proof")
    return tagged("6529.TdhWalletRoot.v1", word(count), leaf)


def verify(sample):
    """Check native encodings. The cycle root still requires independent authentication."""
    h, wallet, proof = fields(sample)
    count = h[2]
    root = wallet_root(wallet, proof, count)
    check(root == blob(sample["walletRoot"]), "wrong wallet proof")
    network = blob(sample["network"])
    day, boundary = uint(sample["day"], 32), uint(sample["boundary"])
    check(any(network) and h[1] < boundary == day * 86400, "wrong daily boundary")
    cycle = tagged("6529.TdhCycleRoot.v1", network, word(day), word(boundary), h[0], word(uint(sample["cutoff"])),
                   blob(sample["block"]), word(h[1]), root, word(count), word(h[3]),
                   word(uint(sample["tdh"])), h[4], word(h[5]))
    check(cycle == blob(sample["root"]), "wrong cycle root")
    return h, wallet, proof


def fixture(directory):
    headers, proofs = [], []
    for day in range(20745, 20751):
        sample = parse((directory / f"{day}.json").read_bytes())
        check(sample["day"] == day, "wrong day order")
        h, wallet, proof = verify(sample)
        if day == 20745:
            source, subject = sample["network"], wallet
        check((sample["network"], wallet) == (source, subject), "different network or wallet")
        headers.append(h)
        proofs.append(proof)
    return encode(TYPES, [subject, headers, proofs])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Daily JSON openings from checked_schedule/run_daily_wallet.py")
    parser.add_argument("--write", action="store_true", help="Create the fixture when absent")
    args = parser.parse_args()
    data = fixture(args.directory)
    if args.write:
        with FIXTURE.open("xb") as f:
            f.write(data)
    check(data == FIXTURE.read_bytes(), "different wallet fixture")
    print(f"Six synthetic wallet proofs and daily headers match the {len(data)}-byte fixture.")
