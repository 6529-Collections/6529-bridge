"""Build the offline, conditional proofshift regression from public evidence.

Run python -B -m tools.r19.shift_boundary EXPORT VERIFIED OUTPUT.
The slot 832 snapshot is a fixture assumption. Only the subsequent six
full-relay batches are rechecked in Foundry. This is no compact proof.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from . import native_relay as wire
from .sepolia import raw

PIN = "0xe84c9c0c736c12120486e3f3c2ad3a150d0c8d2604d0c18dfe605420d794d8fc"
SNAPSHOT = f"(bytes32,bytes32,bytes32,bytes32[6],uint8[8],bytes32[2],{wire.FFG})"
BATCH = f"({wire.FRAME}[],bytes32,bytes32,bytes32,{wire.FFG})"
TYPES = [wire.START, SNAPSHOT, wire.ENTRY + "[]", wire.ENTRY + "[]", BATCH + "[]"]
END_SLOTS = (840, 852, 856, 863, 864, 872)


def load(path):
    return json.loads(path.read_bytes())


def finality(row):
    # In this interval the Rule 3 retention floor has caught up.
    return (row["bits"], (row["prevJustifiedEpoch"], raw(row["prevJustifiedRoot"])),
            (row["justifiedEpoch"], raw(row["justifiedRoot"])),
            (row["finalizedEpoch"], raw(row["finalizedRoot"])),
            row["prevTargetWeight"], row["currTargetWeight"], row["epoch"] - 7)


def snapshot(rows, old):
    # End of slot 832, before the next roster announcement. Epochs 97..104
    # all have this same key order. Only first inclusions set participation.
    ids = [raw(e["keyId"]) for e in old["entries"]]
    masks = [0] * 8
    for slot in range(776, 833):
        for vote in rows[slot]["first"]:
            epoch = vote["slot"] // 8
            if epoch < 97:
                continue
            index = vote["index"]
            check(raw(vote["keyId"]) == ids[index] and vote["slot"] < slot,
                  "different first inclusion")
            masks[epoch - 97] |= 1 << index
    row = rows[832]
    check(row["height"] == 820 and row["epoch"] == 104 and wire.state(row["state"])[11:14]
          == (raw(old["root"]), bytes(32), 0), "different snapshot")
    check(row["finalizedRoot"] == rows[816]["root"] and row["justifiedRoot"] == rows[824]["root"],
          "different prior checkpoints")
    seeds = [raw(rows[s]["randaoMix"]) for s in (823, 831)]
    check(seeds == [raw(rows[s]["seedMix"]) for s in (832, 840)], "different seeds")
    return raw(row["root"]), raw(row["randaoMix"]), raw(old["root"]), ids, masks, seeds, finality(row)


def fixture(directory, verified):
    start = wire.start(load(directory / "profile.json"))
    report = load(verified)
    check(wire.pin(start) == raw(PIN) and report["bootstrap"] == PIN
          and report["slotMs"] == 300000, "different proofshift bootstrap")
    rosters = {r["day"]: r for r in load(directory / "rosters.json")}
    old, new = rosters[20748], rosters[20749]
    rows = {}
    # Twelve slots were missed before this interval, none within it.
    for slot in range(776, 873):
        row = load(directory / f"{slot - 12}.json")
        check(row["slot"] == slot and row["height"] == slot - 12
              and raw(row["network"]) == start[-1][0]
              and (not rows or row["parent"] == rows[slot - 1]["root"]), "different signed branch")
        rows[slot] = row
    prior = snapshot(rows, old)
    check(report["authorizations"][2][1] == old["root"] and
          report["authorizations"][3] == [20749, new["root"], rows[848]["root"]], "different authorization")
    vote, = rows[864]["votes"]
    check((vote["slot"], vote["rosterRoot"], vote["sourceEpoch"], vote["sourceRoot"],
           vote["targetEpoch"], vote["targetRoot"], vote["keyIndices"]) ==
          (863, old["root"], 106, rows[848]["root"], 107, rows[856]["root"], [1]), "different old vote")
    receipts = [r for r in report["receipts"] if r["action"] == "relay" and 820 < r["height"] <= 860]
    check([r["slot"] for r in receipts] == list(END_SLOTS), "different relay boundaries")
    selector = keccak(f"relay({wire.FRAME}[])".encode())[:4]
    first = 833
    batches = []
    for receipt in receipts:
        last = receipt["slot"]
        check((receipt["first"], receipt["height"]) == (first - 12, last - 12), "different heights")
        frames = [wire.frame(rows[s]) for s in range(first, last + 1)]
        digest = keccak(selector + encode([wire.FRAME + "[]"], [frames]))
        check(digest == raw(receipt["dataHash"]), "different full relay payload")
        expected = [["relayed", s - 12, s, rows[s]["root"]] for s in range(first, last + 1)]
        check([e for e in receipt["events"] if e[0] == "relayed"] == expected, "different relay roots")
        if last == 864:
            check(receipt["events"] == [["final", 106, rows[848]["root"], 836],
                                        ["authorized", 20749, new["root"], rows[848]["root"]], *expected],
                  "different transition order")
        row = rows[last]
        batches.append((frames, digest, raw(row["root"]), raw(row["randaoMix"]), finality(row)))
        first = last + 1
    body = encode(TYPES, [start, prior, wire.entries(old), wire.entries(new), batches])
    check(len(body) < 160000 and encode(TYPES, decode(TYPES, body)) == body, "fixture framing")
    return body


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("verified", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = fixture(args.directory, args.verified)
    if args.output.exists():
        check(data == args.output.read_bytes(), "differs from the saved fixture")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("xb") as output:
            output.write(data)
    print(len(data), sha256(data).hexdigest())
