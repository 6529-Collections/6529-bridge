"""Use the isolated charged NETWORK fixture and three pinned roots on a fresh Anvil."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from struct import pack
from types import SimpleNamespace

from eth_abi import encode
from eth_hash.auto import keccak

from identity.verify import member
from reader.codec import check
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import NATIVE_STATE, Lab
from tools.r19.shs_frames import unpack
from tools.r19.state_fixture import verify_absent

from .action import DEST, KIND, LOCAL, NETWORK, POLICY, SCHEMA, Action
from .local import EVENT, advance_time, deploy_policy
from .model import ZERO, h
from .projection import fault, flip

PIN = "ee3163c1d6b04b947c1794ddebeecab2e7183d38dd7511f8ad5ccc7233171f27"
METHOD = "ActionComponent"
ISSUED = 1769475602000
FROM_MS = 1769475660123
UNTIL_MS = 1769734800456


def validate(row, action, height):
    """Re-derive native commitments. No quorum or signed history is supplied."""
    proof = raw(row["stateProof"])
    check(proof[38:458] == raw(row["stateCE"]), "different state")
    state = unpack(proof[38:458])
    words = encode(["bytes32", NATIVE_STATE], [keccak(b"6529.State.v2"), state])
    digest = keccak(words)
    fields = proof[6:38]
    root = h("BlockRoot.v1", (1).to_bytes(32, "big"), digest, fields)
    check(
        state[:5] == (action.network, 20, height, ISSUED + 1000 * (height - 12), 0)
        and state[5] == raw(row["appRoot"])
        and state[11] == raw(row["roster"])
        and digest == raw(row["stateRoot"])
        and root == raw(row["blockRoot"])
        and (height, state[3], 0) == (row["height"], row["timeMs"], row["epoch"]),
        "different component state",
    )
    values = {
        "eventId": action.event_id,
        "authority": NETWORK,
        "policyHash": POLICY,
        "proposalId": action.proposal,
        "network": action.network,
        "key": action.key,
        "actionHash": action.body_hash,
        "actionCE": pack(
            ">Q20s32s32sQQ",
            LOCAL,
            DEST,
            KIND,
            keccak(action.payload),
            action.start,
            action.end,
        ),
    }
    check(all(row[k] == hx(v) for k, v in values.items()), "different action")
    split = [words[i : i + 32] for i in range(0, len(words), 32)]
    if height == 11:
        check(row["value"] is None, "premature record")
        verify_absent(SimpleNamespace(fields=fields, words=split), action.key, proof)
    else:
        # member checks the family and schema and returns the remaining bytes.
        value = SCHEMA + member(hx(proof), fields, split, action.key)
        check(
            value == action.value == raw(row["value"]),
            "record does not authorize the action",
        )
    return root, proof


def read(path):
    body = path.read_bytes()
    check(sha256(body).hexdigest() == PIN, "wrong component file")
    data = json.loads(body)
    rows = data["openings"]
    check(
        data["version"] == 1 and len(rows) == 3 and raw(data["payload"]) == b"\1" * 32,
        "wrong fixture",
    )
    action = Action(
        raw(rows[1]["network"]),
        raw(rows[1]["proposalId"]),
        raw(data["payload"]),
        ISSUED,
        FROM_MS,
        UNTIL_MS,
    )
    samples = [validate(r, action, height) for height, r in enumerate(rows, 11)]
    check(len({r["appRoot"] for r in rows}) == 3, "same app root")
    outcomes = [
        (r["height"], r["op"], r["version"], r["resultCode"]) for r in data["tx"]
    ]
    check(
        outcomes
        == [(10, 264, 2, 0), (11, 265, 2, 0), (12, 268, 2, 0), (13, 268, 2, 8712)]
        and int(data["tx"][3]["charged"]) > 0
        and data["tx"][3]["written"] == 0,
        "different execution",
    )
    return action, samples


def run(action, samples, artifacts, winner):
    """Try either root first. Both orders must lead to the same storage."""
    with chain(timestamp=ISSUED // 1000 - 90) as rpc:
        lab = Lab(rpc, artifacts)
        roots = [s[0] for s in samples]
        deploy_policy(lab, artifacts, METHOD, action.network, 20, *roots)
        event = action.event_id
        check(lab.call(METHOD, "eventId", action.proposal) == event, "wrong event")

        def args(i):
            root, proof = samples[i]
            return root, action.proposal, action.payload, proof

        def records():
            return lab.call(METHOD, "records", event)

        def inspect(i, used):
            result = lab.call(METHOD, "inspect", *args(i))
            check(result == encode(["bytes32", "bool"], [event, used]), "wrong status")

        def refuse(err, arguments, seat=1):
            lab.push(METHOD, "consume", *arguments, seat=seat, refused=err + "()")

        def at(second):
            advance_time(rpc, second)
            return second * 1000

        # A real proof of absence does not create an authorization.
        refuse("WrongAction", args(0))
        at(ISSUED // 1000 + 5)
        refuse("NotUsable", args(1))
        refuse("NotUsable", args(2))
        check(records() == ZERO, "early effect")
        start = action.start // 1000
        end = action.end // 1000
        check(at(start) < action.start, "wrong start test")
        for i in (1, 2):
            fault(lab, "NotUsable()", METHOD, "consume", *args(i))
        check(action.start <= at(start + 1) < action.end, "wrong first second")
        for i in (1, 2):
            inspect(i, False)
        root, prop, payload, proof = args(winner)
        refuse("WrongSource", (ZERO, prop, payload, proof))
        refuse("WrongBlock", (roots[3 - winner], prop, payload, proof))
        refuse("WrongKey", (root, flip(prop, 4), payload, proof))
        refuse("WrongAction", (root, prop, flip(payload, 12), proof))
        refuse("InvalidProof", (root, prop, payload, proof[:-1]))
        check(records() == ZERO, "bad input produced an effect")
        tx = lab.push(METHOD, "consume", *args(winner), seat=winner, preview=3 - winner)
        result, (log,) = tx
        check(
            result == event
            and log["address"] == hx(DEST)
            and log["topics"] == [EVENT, hx(event), hx(prop), hx(root)]
            and log["data"] == hx(payload)
            and records() == payload
            and not log["removed"],
            "wrong effect",
        )
        block = rpc("eth_getBlockByHash", log["blockHash"], False)
        when = int(block["timestamp"], 16)
        check(
            action.issued <= when * 1000 and action.start <= when * 1000 < action.end,
            "wrong time",
        )
        # The later source execution had a new nonce and consumed resources.
        # Both witnesses still refer to exactly the same entitlement.
        for i in (winner, 3 - winner):
            inspect(i, True)
            refuse("AlreadyRecorded", args(i), seat=3 - winner)
        check(at(end) < action.end, "last second")
        for i in (1, 2):
            inspect(i, True)
        check(at(end + 1) >= action.end, "expiry")
        for i in (1, 2):
            refuse("NotUsable", args(i), seat=i)
        check(records() == payload, "changed effect")
        check(sum(t["accepted"] for t in lab.receipts) == 2, "extra effect")
        return {
            "firstHeight": 11 + winner,
            "deliverySeconds": when,
            "usableSeconds": [start + 1, end],
            "outsideSeconds": [start, end + 1],
            "receipts": lab.receipts,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    action, samples = read(args.fixture)
    sessions = [run(action, samples, args.artifacts, n) for n in (1, 2)]
    report = {
        "scope": "isolated three-root NETWORK component on local 31337, no finality",
        "inputSha256": PIN,
        "roots": [hx(root) for root, _ in samples],
        "eventId": hx(action.event_id),
        "actionHash": hx(action.body_hash),
        "sessions": sessions,
    }
    with args.output.open("x", encoding="utf8", newline="\n") as file:
        file.write(json.dumps(report, indent=2) + "\n")
    for session in sessions:
        txs = session["receipts"]
        print(
            session["firstHeight"],
            len(txs),
            "calls",
            len(txs) - 2,
            "refused",
            [(x["gas"], x["size"]) for x in txs if x["accepted"]],
        )
    print(hx(action.event_id), sha256(args.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
