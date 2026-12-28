"""Compare a fresh install, optional v2 reuse and a later paid-by-caller update."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode

from reader.codec import check
from research.r20.day_one import report, totals
from research.r20.day_one_check import PLAN_KEY, ROSTER_KEY
from research.r20.model import OBS, START, ZERO, commitment
from research.r20_bindings.day2 import check_observation
from research.r20_compact import replay
from research.r20_compact.source import make_link
from research.r20_native import day2
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab

from .replay import DAY, NAME, compare, deploy, observed
from .tables import columns, encoded_ids, installed

SUPPORT = {
    264: (90000, 106500, 106500, 0),
    296: (113000, 135000, 135000, 0),
    304: (114000, 135000, 135000, 0),
    312: (113000, 135000, 135000, 0),
    320: (114000, 135000, 135000, 0),
}


def paired(loaded, artifacts, reuse):
    clock, pin, initial, lists, frames, paths = loaded

    def build(old, n, warm):
        return make_link(clock, lists, frames, paths, old, n, installed=warm)

    rows = columns(lists[DAY])[1]
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, artifacts)
        deploy(lab, pin, initial)
        observed_points = []
        saved = []
        costs = {}

        def step(old, n, seat, warm):
            point, tally = replay.submit(
                lab, build(old, n, warm), seat=seat, contract=NAME, version=24
            )
            check(
                tally == SUPPORT[n] and point[1:3] == (n + 16, n + 23), "wrong support"
            )
            costs[n] = totals([lab.receipts[-1]])
            saved.append(point)
            observed_points.append(observed(lab, point))
            for prev in saved:
                check(
                    lab.call(NAME, "observation", prev[0][1]) == commitment(prev),
                    "earlier observation lost",
                )
            return point

        step(0, 264, 1, False)
        if reuse:
            lab.push(
                NAME,
                "reuse",
                paths[264][PLAN_KEY],
                paths[264][ROSTER_KEY],
                rows,
                seat=2,
                preview=1,
            )
            costs["installation"] = totals([lab.receipts[-1]])
        e296 = step(264, 296, 1 if reuse else 2, reuse)
        root = e296[0][9]
        check(
            lab.call(NAME, "identities", DAY) == encoded_ids(root, lists[DAY]),
            "identity reference",
        )
        prior = lab.call(NAME, "latest")
        # The compact profile only accepts disjoint supporting windows.
        for n in (304, 312):
            lab.push(
                NAME,
                "advance",
                replay.evidence(build(296, n, True)),
                seat=1,
                refused="BadSequence()",
            )
            check(lab.call(NAME, "latest") == prior, "overlap changed state")
        last = step(296, 320, 2 if reuse else 1, True)
        check(
            lab.call(NAME, "identities", DAY) == encoded_ids(root, lists[DAY]),
            "different table after a second update",
        )
        check(
            lab.call(NAME, "observation", last[0][10]) == ZERO,
            "unfinalized target accepted",
        )
        lab.push(
            NAME,
            "advance",
            replay.evidence(build(296, 320, True)),
            seat=1 if reuse else 2,
            refused="BadSequence()",
        )
        check(
            lab.call(NAME, "latest") == encode([replay.STATE], [last[0]]),
            "head after duplicate",
        )
        r = report(lab)
        r.update(
            observations=observed_points,
            steps={str(k): v for k, v in costs.items()},
            delivered=totals([x for x in lab.receipts[4:] if x["accepted"]]),
        )
        return r


def run(directory, artifacts, readers):
    loaded = day2.load(directory)
    old, same = paired(loaded, artifacts, False), paired(loaded, artifacts, True)
    check(
        old["runtime"] == same["runtime"]
        and old["observations"] == same["observations"],
        "different accepted states",
    )
    source = same["observations"][0]
    observed_start = decode([OBS], raw(source["abi"]))[0]
    got = check_observation(directory, observed_start, accepted=raw(source["stored"]))
    check(
        (got.pairs_hash, got.weights_hash) == columns(loaded[3][DAY])[0][:2],
        "different native columns",
    )
    consumer = installed(loaded, artifacts, readers)
    check(
        consumer["observation"] == source and consumer["changed"] == 6, "table consumer"
    )
    independent = {}
    for n in (296, 304, 312, 320):
        comp = compare(loaded, artifacts, "reuse", n)
        cand = comp["candidate"]
        check(
            cand["old_support"] == SUPPORT[264]
            and cand["support"] == SUPPORT[n]
            and cand["observations"][0] == source
            and comp["saved"]["gas"] > 0,
            "wrong result",
        )
        if n in (296, 320):
            idx = 1 if n == 296 else 2
            check(
                cand["observations"][1] == same["observations"][idx],
                "different standalone claim",
            )
        independent[str(n)] = comp
    return {
        "scope": "synthetic day2, 6 identities, 6 changed weights, omission 327, no application",
        "profile": day2.PROFILE,
        "history": day2.BLOCKS,
        "closed": day2.CLOSED,
        "anchor": hx(loaded[1]),
        "separateQueries": independent,
        "standaloneTable": consumer,
        "continued": {"full": old, "candidate": same},
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "artifacts", "readers", "output"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    data = run(a.directory, a.artifacts, a.readers)
    with a.output.open("x", encoding="utf8", newline="\n") as out:
        out.write(json.dumps(data, indent=2, sort_keys=True) + "\n")
    for kind, measure in data["continued"].items():
        print(kind, measure["steps"], measure["delivered"])
    print(sha256(a.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
