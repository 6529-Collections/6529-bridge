"""Negative controls and positive reinstallation of changed accounts and keys."""

from dataclasses import replace

from eth_hash.auto import keccak

from reader.codec import check, u
from research.r20.local import remember
from research.r20.model import START
from research.r20_bindings import examples
from research.r20_list import parse_list
from research.r20_weights.replay import _refuse
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import Lab

from .replay import LIST, PLAN, WEIGHTS, bill, install, load, plan, point, update


def example(out, t, version):
    c, snap, args = point(t, version)
    day = t.current.day
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, out)
        install(lab, t, [snap], control=True)
        if version == 1:
            remember(lab, snap)
            lab.push("Handover", "open", *args, seat=1)
            lab.push(PLAN, "open", *args, seat=2, refused="WrongPlan()")
            _refuse(lab, PLAN, "pairTable", (day,), "UnavailableTable()")
            _refuse(
                lab, WEIGHTS, "open", (day, t.current.weights), "UnavailableTable()"
            )
            return {"v1Rejected": True}, lab.receipts
        plan(lab, c, snap, args)
        _refuse(lab, "Handover", "open", args, "WrongPlan()")
        result = {"initial": load(lab, c.previous)}
        if c.previous.pairs_hash != c.current.pairs_hash:
            lab.push(
                WEIGHTS,
                "open",
                day,
                t.current.weights,
                seat=2,
                refused="DifferentKeys()",
            )
            result["refusal"] = bill(lab.receipts[-1:])
            _refuse(lab, WEIGHTS, "openFresh", (day, t.current.weights), "Incomplete()")
            check(
                lab.call(WEIGHTS, "fresh", day) == bytes(32),
                "failed fresh choice persisted",
            )
            _refuse(lab, WEIGHTS, "totals", (day,), "Unavailable()")
            result["reinstall"] = load(lab, c.current, current=True)
            # Even after a fresh book is present, same-list reuse must refuse.
            _refuse(lab, WEIGHTS, "open", (day, t.current.weights), "DifferentKeys()")
            result["table"] = bill([update(lab, c, fresh=True)])
        else:
            _refuse(lab, LIST, "identities", (day,), "Incomplete()")
            result["table"] = bill([update(lab, c)])
        return result, lab.receipts


def tail_case(t):
    # A three-page prefix with one last entry exercises odd carries above
    # and within a page. Both days keep these identities.
    def truncate(r):
        return parse_list(r.day, u(257, 4) + r.entries[4 : 4 + 122 * 257])

    return replace(
        t,
        previous=truncate(t.previous),
        current=truncate(t.current),
        schedule_root=keccak(b"independent three-page shape"),
    )


def run(out, t):
    cases = examples()
    selected = {
        "v1": cases["changed-weight"],
        "weight": cases["changed-weight"],
        "account": cases["changed-account"],
        "churn": cases["churn"],
        "tail": tail_case(t),
    }
    results = {}
    receipts = {}
    for name, item in selected.items():
        results[name], receipts[name] = example(out, item, 1 if name == "v1" else 2)
        print("passed", name, flush=True)
    return results, receipts
