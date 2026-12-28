"""Generate the two fixed SetRecord demonstrations shared with the offline SDK."""

import json
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_list import example
from tools.r19.daily_cost import hx

from .action import DEST, KIND, LOCAL, NETWORK, POLICY, TYPE
from .model import OBS, action, commitment, snapshot
from .projection import bad_authorizations

FIELDS = [
    "network",
    "blockRoot",
    "stateRoot",
    "epoch",
    "slot",
    "height",
    "nativeTimeMs",
    "rule",
    "scheduleRoot",
    "rosterRoot",
    "continuation",
    "verifierVersion",
]
SELECTOR = keccak(("consume(" + OBS + ",bytes32,bytes32,bytes)").encode())[:4]


def fields(o):
    return {
        name: (hx(value) if type(value) is bytes else str(value))
        for name, value in zip(FIELDS, o, strict=True)
    }


def vector(sample, a):
    proof = sample.prove(a.key)
    o = sample.observed
    encoded = SELECTOR + encode(
        [OBS, "bytes32", "bytes32", "bytes"], [o, a.proposal, a.payload, proof]
    )
    return {
        "selected": fields(o[0]),
        "realizedAt": str(o[1]),
        "supportedThrough": str(o[2]),
        "votingRoster": hx(o[3]),
        "observationHash": hx(commitment(o)),
        "proposalId": hx(a.proposal),
        "eventId": hx(a.event_id),
        "payload": hx(a.payload),
        "actionHash": hx(a.body_hash),
        "issuedAtMs": str(a.issued),
        "validFromMs": str(a.start),
        "validUntilMs": str(a.end),
        "key": hx(a.key),
        "value": hx(a.value),
        "proof": hx(proof),
        "transactionInputHash": hx(keccak(encoded)),
    }


def vectors():
    t = example()
    a, b = action(t, 1), action(t, 2, 1)
    app = {a.key: a.value, b.key: b.value}
    first = snapshot(
        t, 296, {**app, **{r.key: v for _, r, v, _ in bad_authorizations(t)}}
    )
    last = snapshot(t, 304, app)
    return {
        "authority": "fixed-examples-only",
        "destinationChainId": str(LOCAL),
        "receiver": hx(DEST),
        "authorityId": hx(NETWORK),
        "policyHash": hx(POLICY),
        "actionType": hx(KIND),
        "typeHash": hx(TYPE),
        "examples": [vector(first, a), vector(last, b), vector(last, a)],
    }


def compare_receipts(rows):
    inputs = [
        row["calldata"]
        for row in rows
        if row["action"] == "RecordReceiver.consume"
        and (row["accepted"] or row["refused"] == "AlreadyRecorded()")
    ]
    a, b, c = vectors()["examples"]
    check(
        inputs == [x["transactionInputHash"] for x in (a, a, c, b)],
        "unexpected contract inputs",
    )


if __name__ == "__main__":
    with Path(__file__).with_name("examples.json").open("x", encoding="utf-8") as out:
        json.dump(vectors(), out, indent=2, sort_keys=True)
        out.write("\n")
