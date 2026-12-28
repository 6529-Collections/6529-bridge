"""Prepare the public synthetic Sepolia example offline. No RPC, keys or signing."""

import argparse
import json
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

ROOT = Path(__file__).resolve().parents[2]
HISTORY = ROOT / "fixtures/r19/checked-schedule/history.json"
BUILD = ROOT / "work/sepolia-out/SepoliaIdentity.sol"
CHAIN = 11155111


def raw(s):
    return bytes.fromhex(s.removeprefix("0x"))


def arg_type(item):
    t = item["type"]
    if not t.startswith("tuple"):
        return t
    return "(" + ",".join(map(arg_type, item["components"])) + ")" + t[5:]


def calldata(contract, name, *values):
    row, = [f for f in contract["abi"] if f.get("name", f["type"]) == name]
    types = list(map(arg_type, row["inputs"]))
    if name == "constructor":
        prefix = raw(contract["bytecode"]["object"])
    else:
        prefix = keccak((name + "(" + ",".join(types) + ")").encode())[:4]
    return "0x" + (prefix + encode(types, values)).hex()


def frame(b):
    txs = [(t["code"], t["detail"], int(t["feePaid"]), t["ruUsed"], raw(t["id"]),
            raw(t["signatures"]), len(raw(t["encoded"]))) for t in b["txs"]]
    votes = [(raw(v["encoded"]), v["keyIndices"], raw(v["uncompressed"])) for v in b["votes"]]
    return (txs, list(map(raw, b["auth"])), raw(b["context"]), raw(b["randaoUncompressed"]),
            raw(b["header"]), raw(b["proposalUncompressed"]), raw(b["state"]), votes)


def roster(day):
    return [(raw(e["account"]), e["active"], e["first"], raw(e["keyId"]), raw(e["pubkey"]),
             raw(e["uncompressed"]), int(e["weight"])) for e in day["entries"]]


def daily_opening(history, proofs):
    wallets = sorted(map(raw, history["wallets"]))
    i = index = wallets.index(raw(history["wallet"]))
    standing = (keccak(wallets[i]), 90000, 90000, 1)
    leaves = [keccak(encode(["bytes32", "address", "bytes32", "uint64", "uint64", "uint8"],
                            [keccak(b"6529.TdhWalletLeaf.v1"), w, keccak(w), 90000, 90000, 1]))
              for w in wallets]
    siblings = []
    while len(leaves) > 1:
        if (i ^ 1) < len(leaves):
            siblings.append(leaves[i ^ 1])
        leaves = [keccak(keccak(b"6529.MerkleNode.v1") + leaves[j] + leaves[j+1])
                  if j+1 < len(leaves) else leaves[j] for j in range(0, len(leaves), 2)]
        i //= 2
    return raw(proofs["meta"]), raw(proofs["tdhDay"]), standing, index, siblings


def prepare(replay_address):
    if len(raw(replay_address)) != 20 or not any(raw(replay_address)):
        raise ValueError("Expected the nonzero address of the Sepolia replay")
    h = json.loads(HISTORY.read_bytes())
    relay = json.loads((BUILD / "SepoliaIdentityReplay.json").read_bytes())
    demo = json.loads((BUILD / "SepoliaStandingDemo.json").read_bytes())
    blocks = h["blocks"][:35]
    roots = [raw(b["root"]) for b in blocks]
    if keccak(b"".join(roots)).hex() != "a5c5f994e1abb2e4203cf08b0a8a08962d2467d3cdbf02b8640c46a6ea14b263":
        raise ValueError("Unexpected identity history")
    calls = []

    def add(label, target, contract, name, *args):
        calls.append(dict(label=label, target=target, data=calldata(contract, name, *args)))

    add("deploy-replay", None, relay, "constructor", roots)
    add("deploy-demo", None, demo, "constructor", replay_address)
    for start, end in ((432, 437), (438, 443), (444, 449), (450, 455), (456, 461), (462, 464), (465, 466)):
        if start in (432, 456):
            day = h["rosters"][(start - 432) // 24]
            add(f"roster-{day['day']}", "replay", relay, "openRoster", day["day"], roster(day))
        add(f"relay-{start}-{end}", "replay", relay, "relayBatch", list(map(frame, blocks[start-432:end-431])))
        if end in (464, 466):
            b = blocks[end - 432 - 8]
            p = b["proofs"]
            add(f"record-{b['height']}", "demo", demo, "record", raw(b["root"]), b["height"],
                (raw(p["binding"]), raw(p["principal"]), raw(p["nic"])), raw(p["rep"]), daily_opening(h, p))
    return dict(chainId=CHAIN, replay=replay_address, wallet=h["wallet"], principal=h["principal"], calls=calls)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay_address", help="address of the Sepolia replay instance")
    print(json.dumps(prepare(parser.parse_args().replay_address), indent=2))
