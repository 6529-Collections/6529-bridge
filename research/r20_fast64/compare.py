"""Compare V25 and V26 on the same claims, transaction bytes, senders and verdicts."""

import json
from hashlib import sha256

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.day_one import totals
from research.r20_native.replay import describe
from tools.r19.daily_cost import hx
from tools.r19.shs_cost import STATE


def observed(frame, t, version):
    slot, block, state_root, _ = describe(frame)
    state = frame[1]
    claim = (
        state[0],
        block,
        state_root,
        state[4],
        slot,
        state[2],
        state[3],
        state[1],
        state[16],
        state[11],
        describe(t)[1],
        version,
    )
    # Static tuple flattened independently from model.commitment.
    wire = encode(
        [STATE, "uint64", "uint64", "bytes32"], [claim, slot + 16, slot + 23, state[11]]
    )
    return hx(keccak(wire))


def claims(before, after, frames):
    check(len(before) == len(after) == 23, "wrong number of claims")
    for a, b in zip(before, after, strict=True):
        slot = a["slot"]
        for version, row in ((25, a), (26, b)):
            check(
                row["observed"]
                == observed(frames[slot - 1], frames[slot + 15], version),
                "claim mismatch",
            )
        check(
            a["observed"] != b["observed"] and dict(a, observed=b["observed"]) == b,
            "unexpected observation difference",
        )


def summary(result):
    ok = [r for r in result["receipts"] if r["accepted"]]
    bad = [r for r in result["receipts"] if not r["accepted"]]
    calls = [r for r in ok if r["action"].endswith(".advance")]
    return {
        "runtime": result["runtime"],
        "accepted": totals(ok),
        "refused": totals(bad),
        "byMethod": result["charges"],
        "setup": totals(ok[:4]),
        "maxUpdateGas": max(r["gas"] for r in calls),
        "historySha256": sha256(
            json.dumps(result["history"], sort_keys=True).encode()
        ).hexdigest(),
    }


def compare(before, after, frames):
    claims(before["history"], after["history"], frames)
    check(
        before.get("eligibility") == after.get("eligibility"), "different eligibility"
    )
    trace = []
    for i, (a, b) in enumerate(zip(before["receipts"], after["receipts"], strict=True)):
        keys = ("action", "seat", "preview", "sender", "accepted", "refused", "number")
        if i >= 4:
            keys += ("calldata", "size", "nonzero")
        check(all(a[k] == b[k] for k in keys), "different bytes or verdict")
        trace.append(
            [a["action"], a["refused"], a["size"], b["size"], a["gas"], b["gas"]]
        )
    for name in ("R20Body", "R20Proofs"):
        check(before["runtime"][name] == after["runtime"][name], "helper drift")
    for name in ("PairPermit", "R20Medium"):
        check(before["runtime"][name] != after["runtime"][name], "wrong version")
    return {"V25": summary(before), "V26": summary(after), "receipts": trace}
