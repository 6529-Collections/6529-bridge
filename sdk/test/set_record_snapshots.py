"""Authenticate the optional local destination paths with the existing py-trie reader."""

import argparse
import json
import subprocess
from hashlib import sha256
from pathlib import Path

import rlp
from eth_hash.auto import keccak

from reader.codec import blob, check
from research.r20_destination.storage import lookup
from research.r20_reuse.outbound import CLOSED, SLOTS
from tools.r19.daily_cost import hx

# These are separately retained simulator header/deployment pins. They confer
# no authority on a public chain. A fresh capture needs its own trusted pins.
PINS = {
    "direct": "38ac0e1d551251f16e3ad051a816fc2a8ca226e7587fd1f535d2a8b5789ea9bd",
    "bundle": "b4f313fbe25c6033a9490a8a489df8a4773fdb7be5f49a028db6e22cbd84910a",
    "single": "f572a12eff78dd6a21a14a2c7f285c00af4b805326ed3a9652be8f1f69ca44a6",
    "ready": "bc9de89091547e9b109d1574bd63cb96df93093da65ab5ca608ca5a02430041d",
    "published": "87e73865a6efebc45543cdcd5d5b382c81567468b6bd61280da3a12de9dc7c01",
    "full": "211176871d36754d8f5ba6075f5bfe83c3ac1107e64da988df63e1f8fb238de9",
}


def read(file, digest):
    data = file.read_bytes()
    check(sha256(data).hexdigest() == digest, "different local pin")
    return json.loads(data)


def snapshot(point, pin, header, roots):
    """Preverify exact requests before passing their raw replies through a pipe."""
    replies = []

    def verify(root, key, nodes):
        value = lookup(root, key, nodes)
        replies.append(
            {
                "request": {"root": hx(root), "keyHash": hx(key), "nodes": nodes},
                "value": hx(value) if value else None,
            }
        )
        return value

    for role, keys in (("archive", roots), ("receiver", [pin["event"]])):
        row = point[role]
        address = blob(pin[role]["address"], 20)
        leaf = verify(blob(header["stateRoot"]), keccak(address), row["accountProof"])
        storage = rlp.decode(leaf)[2]
        for key, item in zip(keys, row["storageProof"], strict=True):
            slot = keccak(blob(key) + bytes(32))
            verify(storage, keccak(slot), item["proof"])
    proof = {k: point[k] for k in ("header", "archive", "receiver")}
    return {"proof": proof, "replies": replies}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sealed", type=Path)
    parser.add_argument("captures", type=Path)
    args = parser.parse_args()
    files = read(args.sealed / "CLOSED.json", CLOSED)["sha256"]
    states = read(args.sealed / "history/states.json", files["history/states.json"])
    roots = [states[slot]["root"] for slot in SLOTS]
    sessions = []
    for mode, digest in PINS.items():
        pin = read(args.captures / f"{mode}.pin.json", digest)
        data = json.loads((args.captures / f"{mode}.json").read_bytes())
        check(pin["mode"] == data["mode"] == mode, "different session")
        check(data["chainId"] == pin["chainId"] == 31337, "wrong local chain")
        for name in ("archive", "receiver"):
            code = blob(data["code"][name], None, limit=24576)
            check(hx(keccak(code)) == pin[name]["codeHash"], "different runtime")
        points = {}
        for stage in ("before", "after", "header", "expired"):
            point = data if stage == "header" else data[stage]
            points[stage] = snapshot(point, pin, pin[stage], roots)
        sessions.append(
            {"pin": pin, "observations": data["observations"], "points": points}
        )
    script = Path(__file__).with_name("set-record-snapshots.mjs")
    subprocess.run(
        ["node", str(script), str(args.sealed)],
        input=json.dumps(sessions).encode(),
        check=True,
    )


if __name__ == "__main__":
    main()
