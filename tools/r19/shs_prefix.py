"""Prepare the exact BLS prefix for the isolated proofnic native SHS transition.

Run a fresh local reference relay through slot 287, without consuming the
reference branch's slot 288. Export the agreed native duty inputs and the
incoming list authorized by the earlier roster. No SHS grants or key material
other than the native public keys are read here.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from . import native_relay as wire
from .daily_cost import chain, hx, send
from .native_delivery import FEED, LATEST, calldata, load, raw, receipt_events
from .sepolia import ROOT

ANCHOR = raw("0x9e6c02434ef6cb98338e99a47d4a6f7e23471ee19055fbda4acad31ea1e61782")
HEAD = raw("0x78be6d34d74cedf7b16f181d9789a8663aed39818f4121aed61c2c31b453ae45")
LAYOUT = [wire.START, wire.ENTRY + "[]", wire.ENTRY + "[]", wire.FRAME + "[]"]
SUBSET = ("height", "slot", "epoch", "rule", "root", "parent", "header", "fieldsHash", "network", "timeMs",
          "state", "stateCommitment", "context", "randaoMix", "seedMix", "committeeSeed", "bits",
          "prevJustifiedEpoch", "prevJustifiedRoot", "justifiedEpoch", "justifiedRoot", "finalizedEpoch",
          "finalizedRoot", "prevTargetWeight", "currTargetWeight")


def prefix(directory, artifacts):
    profile = load(directory / "profile.json")
    initial = wire.start(profile)
    check(wire.pin(initial) == ANCHOR and initial[4][-1] == raw(profile["scheduleRoot"]), "wrong release")
    lists = {r["day"]: r for r in load(directory / "rosters.json") if r["day"] in (20746,20747)}
    entries = [wire.entries(lists[d]) for d in (20746, 20747)]
    rows = [load(directory / f"{h}.json") for h in range(1, 288)]
    history = sha256()
    participation = {34:set(),35:set()}
    for height, row in enumerate(rows, 1):
        check(row["slot"] == row["height"] == height and row["rule"] == 1 and row["day"] == 20746,
              "different BLS prefix")
        data = raw(row["raw"])
        history.update(len(data).to_bytes(8, "big"))
        history.update(data)
        for v in row["first"]:
            e = v["slot"] // 8
            if e in participation:
                participation[e].add(v["index"])
    parent = rows[-1]
    check(raw(parent["root"]) == HEAD and parent["epoch"] == 35, "different parent")
    frames = [wire.frame(r) for r in rows]
    abi = encode(LAYOUT, [initial,*entries,frames])
    feed = load(artifacts / "NativeRelay.sol/NativeRelay.json")
    receipts = []
    with chain() as rpc:
        def read(name, *args):
            data = calldata(feed, name, *args)
            return raw(rpc("eth_call", {"to":hx(FEED), "data":data}, "latest"))

        def push(name, *args):
            data = calldata(feed, name, *args)
            bill = send(rpc, name, data, FEED if name == "constructor" else None)
            header = rpc("eth_getBlockByNumber", "latest", False)
            tx, = header["transactions"]
            rec = rpc("eth_getTransactionReceipt", tx)
            check(rec["blockHash"] == header["hash"] and rec["status"] == "0x1", "wrong receipt")
            receipts.append(dict(**bill, tx=tx, dataHash=hx(keccak(raw(data))), events=receipt_events(rec)))

        push("constructor", ANCHOR, initial)
        check(read("bootstrap") == ANCHOR and read("head") == initial[2], "wrong deployment")
        push("openRoster", 20746, entries[0])
        for start in range(0, len(rows), 12):
            push("relay", frames[start:start+12])
            expected = rows[min(len(rows), start+12)-1]
            check(read("head") == raw(expected["root"]), "different BLS head")
            state = wire.matches(read("finality"), expected)
        check(state[-1] == 34 and read("mix") == raw(parent["randaoMix"]), "wrong retention or mix")
        latest = decode(LATEST, read("latest"))
        check(latest[:5] == (raw(rows[263]["root"]), 33, 264, 264, 1), "unexpected finality")
        check(read("authorized",20747) == raw(lists[20747]["root"]), "unconfirmed next roster")
        push("openRoster",20747,entries[1])
        for d, roster in lists.items():
            check(read("roster",d) == encode(["bytes32", "uint256", "uint64", "uint64", "uint64"],
                  [raw(roster["root"]),len(roster["entries"]),roster["w"],roster["x"],roster["f"]]),
                  "different weighted roster")
        for e, included in participation.items():
            for i, entry in enumerate(lists[20746]["entries"]):
                check(read("seen",e,raw(entry["keyId"])) == encode(["bool"],[i in included]), "wrong participation")
            target = rows[e*8-1]
            check(read("targets",e) == encode(["bytes32","uint64","uint64","bytes32"],
                  [raw(target["root"]),target["slot"],target["height"],raw(lists[20747]["root"])]),
                  "wrong epoch target")
    accepted = dict(profile="proofnic-bls-before-shs-v1", bootstrap=hx(ANCHOR), activation=profile["activationId"],
                    network=profile["network"],scheduleRoot=profile["scheduleRoot"], genesis=profile["anchorRoot"],
                    genesisFilesRoot=profile["genesisFilesRoot"], historySha256=history.hexdigest(),
                    cutoverSlot=288, firstDay=20746, slotsPerDay=288, slotsPerEpoch=8, voteInclusionEpochs=2,
                    schedule=[r["activatedRoot"] for r in profile["schedule"]], prefixAbiSha256=sha256(abi).hexdigest(),
                    parent={k:parent[k] for k in SUBSET}, oldestEpoch=state[-1],
                    targets={e:rows[e*8-1]["root"] for e in (33,34,35)},
                    seedMix={35:rows[270]["randaoMix"],36:rows[278]["randaoMix"],37:parent["randaoMix"]},
                    participation={e:sorted(bits) for e,bits in participation.items()},
                    finalized=dict(epoch=33,height=264,slot=264,root=hx(latest[0]),seenAtHeight=280),
                    rosters=list(lists.values()))
    check(accepted["seedMix"][35] == parent["seedMix"], "wrong seed")
    return accepted, abi, receipts


def save(path, data):
    if path.exists():
        check(path.read_bytes() == data, "different existing prefix")
    else:
        with path.open("xb") as out:
            out.write(data)


def contrast(directory):
    """Keep the reference BLS successor separate. Only its late vote can cross."""
    block = load(directory / "288.json")
    vote, = block["votes"]
    check(raw(block["parent"]) == HEAD and block["slot"] == 288 and vote["slot"] == 287
          and raw(vote["head"]) == HEAD, "different control block")
    return encode([wire.FRAME, "bytes"], [wire.frame(block), raw(vote["encoded"])])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--artifacts", type=Path, default=ROOT / "work/foundry-out")
    parser.add_argument("--fixtures", type=Path, help="save the prefix and a separate rejected BLS successor")
    args = parser.parse_args()
    doc, abi, receipts = prefix(args.directory, args.artifacts)
    args.output.mkdir(exist_ok=True)
    data = (json.dumps(doc,sort_keys=True,indent=2)+"\n").encode()
    save(args.output/"prefix.abi",abi)
    save(args.output/"accepted.json",data)
    if args.fixtures:
        save(args.fixtures/"prefix.abi",abi)
        save(args.fixtures/"bls-control.abi", contrast(args.directory))
    print(sha256(data).hexdigest(),doc["prefixAbiSha256"],len(receipts),sum(r["gas"] for r in receipts))
    with (args.output / "receipts.json").open("x") as out:
        json.dump(receipts,out)
