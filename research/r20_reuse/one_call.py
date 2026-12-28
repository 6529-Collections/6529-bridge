"""One local call for daily weights, a compact proof and a zero-value record.

The fixture anchor and the destination contracts are independent of any
submitted data. Use two other senders to exercise both kinds of preemption.
"""

import argparse
import json
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check, u
from research.r20 import local
from research.r20.day_one import totals
from research.r20.model import START, ZERO
from research.r20_compact import replay
from research.r20_compact.source import make_link
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata, raw
from tools.r19.shs_cost import Lab

from . import outbound as src
from .deliver import clock, confirm_delivery, finish, proof_for
from .replay import NAME, REUSED, deploy, table
from .tables import columns
from .walk import Walk

COURIER = "PairDelivery"
TARGET = "PairRecord"


def plan(loaded, action, prior):
    """Choose the observed fields from the source before contacting either relayer."""
    c, _, _, lists, frames, paths = loaded
    first = src.SLOTS[0]
    link = make_link(c, lists, frames, paths, src.FIX, first, installed=True)
    e = frames[first - 1]
    slot, root, state, _ = replay.describe(e)
    t, target = replay.describe(link[-1][0])[:2]
    s = e[1]
    selected = (
        s[0],
        root,
        state,
        s[4],
        slot,
        s[2],
        s[3],
        s[1],
        s[-1],
        s[11],
        target,
        24,
    )
    obs = (selected, t, first + 23, s[11])
    check(
        prior[0][4] == src.FIX and slot == first and t == first + 16,
        "unsupported prior or target",
    )
    plan, roster = (
        paths[src.FIX][hx(bytes.fromhex(key) + u(src.DAY, 4))]
        for key in ("0c29", "0c17")
    )
    weights = columns(lists[src.DAY])[1]
    request = (prior[0][1], root, src.DAY, plan, roster, weights, replay.evidence(link))
    return link, (
        request,
        obs,
        action.proposal,
        action.payload,
        proof_for(paths, first, action),
    )


def setup(lab, loaded, artifacts, helpers):
    _, pin, initial, _, _, _ = loaded
    deploy(lab, pin, initial)
    trusted = local.origin(
        lab, NAME, pin, src.NETWORK_ID, src.SCHEDULE, verifier_version=24
    )
    local.deploy_receiver(lab, trusted, artifacts)
    lab.out = helpers
    lab.push(COURIER, "constructor", *trusted[:3])
    lab.push(TARGET, "constructor", lab.addresses[COURIER], lab.addresses[local.APP])
    check(
        lab.call(COURIER, "bootstrap") == pin
        and lab.call(COURIER, "runtime") == trusted[1],
        "wrapper origin",
    )
    return Walk(lab, loaded)


def run(loaded, action, options, mode):
    _, _, _, lists, _, paths = loaded
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, options.archive)
        walk = setup(lab, loaded, options.artifacts, options.helpers)
        prefix = len(lab.receipts)
        for i, slot in enumerate(range(264, 5760, 288)):
            clock(lab, slot + 23)
            prior = walk.advance(slot, 1 + i % 2)
        check(len(lab.receipts) - prefix == 20 and prior[2] == 5759, "prefix")
        link, args = plan(loaded, action, prior)
        req, expected, proposal, payload, proof = args
        root = req[1]
        check(lab.call(NAME, "table", src.DAY) == ZERO * 6, "unprepared table required")

        def snapshot():
            return (
                lab.call(NAME, "latest"),
                lab.call(NAME, "observation", root),
                lab.call(NAME, "supportedSlot"),
                lab.call(NAME, "table", src.DAY),
                lab.call(local.APP, "records", action.event_id),
            )

        def reject(bad, code):
            before = snapshot()
            lab.push(TARGET, "publish", *bad, seat=1, refused=code)
            check(snapshot() == before, "partial installation")

        digest = hx(keccak(raw(calldata(lab.artifacts[TARGET], "publish", *args))))
        start = len(lab.receipts)
        if mode == "single":
            clock(lab, 5771)
            reject(args, "NotUsable()")
            check(lab.receipts[-1]["calldata"] == digest, "wrong early attempt")
        clock(lab, 5799)
        if mode == "single":
            reject((req, expected, proposal, b"\x02" * 32, proof), "WrongAction()")
            reject(
                ((*req[:5], columns(lists[src.DAY - 1])[1], req[-1]), *args[1:]),
                "InvalidWeights()",
            )
            reject(
                (
                    req,
                    (expected[0], expected[1], expected[2] + 1, expected[3]),
                    *args[2:],
                ),
                "Unavailable()",
            )
            reject(
                (
                    req,
                    expected,
                    proposal,
                    payload,
                    proof_for(paths, src.SLOTS[1], action),
                ),
                "WrongBlock()",
            )
            check(
                lab.call(NAME, "table", src.DAY) == ZERO * 6, "retained failed record"
            )
        elif mode == "ready":
            lab.push(NAME, "reuse", *req[3:6], seat=1, preview=2)
        elif mode == "published":
            # Another caller wins the race with the original full list.
            # The record can still be used separately without another update.
            published = walk.advance(src.SLOTS[0], 1)
            check(published == expected, "preempting observation")
            reject(args, "Stale()")
            check(
                lab.receipts[-1]["calldata"] == digest,
                "different preempted transaction",
            )
            local.consume(lab, expected, action, proof, seat=2)
        else:
            raise ValueError(mode)
        if mode != "published":
            answer, logs = lab.push(TARGET, "publish", *args, seat=2, preview=1)
            check(answer == action.event_id, "wrong event id")
            row = confirm_delivery(lab, walk, action, link, expected, logs)
            check(row["calldata"] == digest, "different bytes accepted")
            changes = [x for x in logs if x["topics"][0] == REUSED]
            check(len(changes) == int(mode == "single"), "unexpected table update")
            reject(args, "Stale()")
            check(lab.receipts[-1]["calldata"] == digest, "different repeat")
        success = totals([x for x in lab.receipts[start:] if x["accepted"]])
        check(
            success["count"] == (1 if mode == "single" else 2)
            and lab.call(NAME, "table", src.DAY)
            == table(
                lists[src.DAY], expected[3], 0 if mode == "published" else src.DAY - 1
            ),
            "wrong charge count or usable table",
        )
        clock(lab, 5823)
        later = walk.advance(src.SLOTS[1], 1)
        for name in (COURIER, TARGET, local.APP, NAME):
            check(
                rpc("eth_getBalance", lab.addresses[name], "latest") == "0x0",
                "received value",
            )
        return dict(
            proposed=digest,
            fromOldCheckpointToAction=success,
            history=walk.published,
            **finish(
                lab,
                NAME,
                (expected, later),
                paths,
                action,
                src.SLOTS[0],
                extra_delivery=TARGET + ".publish",
            ),
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    for x in ("archive", "artifacts", "helpers", "output"):
        p.add_argument("--" + x, type=Path, required=True)
    opt = p.parse_args()
    check(not opt.output.exists(), "output exists")
    loaded, a = src.load(opt.source)
    runs = {}
    for mode in ("single", "ready", "published"):
        r = run(loaded, a, opt, mode)
        print(mode, r["fromOldCheckpointToAction"], flush=True)
        runs[mode] = r
    for key in ("observations", "runtime", "proposed"):
        check(
            all(r[key] == runs["single"][key] for r in runs.values()),
            "session mismatch " + key,
        )
    with opt.output.open("x", encoding="utf-8") as f:
        json.dump(
            {
                "scope": "local zero-value record trial only",
                "profile": src.PROFILE,
                "seal": src.CLOSED,
                "pin": hx(src.PIN),
                "event": hx(a.event_id),
                "runs": runs,
            },
            f,
            indent=2,
        )
        f.write("\n")


if __name__ == "__main__":
    main()
