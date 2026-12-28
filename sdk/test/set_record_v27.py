"""Feed the SDK independently checked V27 paths from two sealed local captures."""

import argparse
import json
import subprocess
from hashlib import sha256
from pathlib import Path

import rlp
from eth_hash.auto import keccak

from reader.codec import blob, check, u
from research.r20_destination.storage import lookup
from research.r20_reuse.outbound import CLOSED, SLOTS
from tools.r19.daily_cost import hx


def read(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest, "different pinned input")
    return json.loads(data)


def state(point, pin, header, roots):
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

    check(point["header"] == header, "different pinned header")
    keys = [keccak(blob(root) + bytes(32)) for root in roots]
    keys.extend(u(i, 32) for i in (2, 3, 23, 28))
    event = keccak(blob(pin["event"]) + bytes(32))
    for role, slots in (("archive", keys), ("receiver", [event])):
        account = point[role]
        address = blob(pin[role]["address"], 20)
        leaf = verify(
            blob(header["stateRoot"]), keccak(address), account["accountProof"]
        )
        storage = rlp.decode(leaf)[2]
        for slot, item in zip(slots, account["storageProof"], strict=True):
            verify(storage, keccak(slot), item["proof"])
    proof = {k: point[k] for k in ("header", "archive", "receiver")}
    return {"proof": proof, "replies": replies}


def session(folder, digest, mode, roots):
    pin = read(folder / "pin.json", digest)
    run = read(folder / "run.json", pin["reference"])
    capture = json.loads((folder / "evidence.json").read_bytes())
    check(pin["mode"] == run["mode"] == capture["mode"] == mode, "wrong session")
    check(pin["chainId"] == capture["chainId"] == 31337, "wrong destination")
    for role in ("archive", "receiver"):
        code = blob(capture["code"][role], None, limit=24576)
        check(keccak(code) == blob(pin[role]["codeHash"]), "different runtime")
    points = {}
    for name in ("before", "after", "header", "expired"):
        point = capture if name == "header" else capture[name]
        points[name] = state(point, pin, pin[name], roots)
    (receipt,) = (r for r in run["receipts"] if r["tx"] == run["delivered"])
    call = (folder / f"{int(receipt['number'])}.bin").read_bytes()
    check(receipt["accepted"] and hx(keccak(call)) == receipt["calldata"], "delivery")
    return {"pin": pin, "run": run, "points": points, "call": hx(call)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sealed", type=Path)
    parser.add_argument("wire", type=Path)
    parser.add_argument("captures", type=Path)
    parser.add_argument("checked_pin", help="separately trusted pin.json SHA-256")
    parser.add_argument("direct_pin", help="separately trusted pin.json SHA-256")
    parser.add_argument(
        "--prefix", default="p", help="shared prefix of the two capture directories"
    )
    args = parser.parse_args()
    check(args.prefix.isascii() and args.prefix.isalnum(), "bad capture prefix")
    files = read(args.sealed / "CLOSED.json", CLOSED)["sha256"]
    states = read(args.sealed / "history/states.json", files["history/states.json"])
    roots = [states[slot]["root"] for slot in SLOTS]
    sessions = [
        session(args.captures / (args.prefix + mode), digest, mode, roots)
        for mode, digest in (("checked", args.checked_pin), ("direct", args.direct_pin))
    ]
    script = Path(__file__).with_name("set-record-v27-captures.mjs")
    subprocess.run(
        ["node", str(script), str(args.sealed), str(args.wire)],
        input=json.dumps(sessions).encode(),
        check=True,
        timeout=90,
    )


if __name__ == "__main__":
    main()
