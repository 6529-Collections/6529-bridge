"""Compare short measured routes to the same day transition, starting at a common anchor."""

import json

from .inputs import audit, check, delayed_summary, sealed
from .model import coverage, duplicate, readiness, stats
from .rollover import phase

ROUTES = {
    (324, 331): "a3f728f3f65755610c4de41822aad76e2b16e9f87951c31cec26d3e7c23278a4",
    (324, 350): "d9cbbe9e445de306d09e95ae35c42af07ab2f0bc62cae20ba6f5b47739503ffc",
    (328, 331): "6ba38bd4378c9d6a52ff4f1e1077221798e806e29d797849038e139b27d3b4d7",
    (328, 350): "19414423a81feaf62ac2c18214f3ab11f830e2139c630bedc1e664dfdfe36a55",
}


def verify(data, predecessor, prepare, report):
    rows = report["updates"]
    actual = {r["epoch"]: r for r in data["updates"]}
    expected = [320, 324] + ([328] if predecessor == 328 else []) + [prepare, 362]
    check(report["bootstrap"] == json.loads(delayed_summary.SUMMARY.read_bytes())["bootstrap"]
          and [r["epoch"] for r in rows] == expected
          and [r["epoch"] for r in rows if "authorizes" in r] == [prepare]
          and rows[-2]["authorizes"] == 20747, "different preparation path")
    previous = 0
    for r, repeat, app in zip(rows, report["repeats"], report["observations"], strict=True):
        epoch = r["epoch"]
        audit(r, data["records"][epoch], previous)
        check(all(r[k] == actual[epoch][k] for k in
                  ("root", "state", "weight", "active", "supportSlot", "target", "end"))
              and repeat["action"] == "duplicate" and repeat["sender"] != r["sender"]
              and repeat["number"] == r["number"]+1 and repeat["gas"] == duplicate(r)
              and all(repeat[k] == r[k] for k in ("size", "nonzero", "calldata"))
              and app["epoch"] == epoch and app["root"] == r["root"]
              and app["stateCommitment"] == r["state"] and app["destinationHash"] == repeat["block"]
              and app["status"] == "verified" and app["walletTDH"] == app["identityTDH"] == 25663,
              "different receipt, repeat or application result")
        r.update(lossGas=repeat["gas"], observedSlot=r["supportSlot"])
        previous = r["end"]
    return rows


def compare(rows, candidates, terms, wrapper, prices, losses, lifetimes):
    before, auth, following = rows[-3:]
    cases = []
    for price in prices:
        for n in losses:
            quotes = [phase(t, p, terms, price, n, wrapper) for p, t in zip(rows, rows[1:])]
            cases.append(dict(price_wei=price, losses=n,
                              authorization=quotes[-2], new_day=quotes[-1],
                              combined_required_wei=sum(t["required_wei"] for t in quotes[-2:]),
                              path_after_324_wei=sum(t["required_wei"] for t in quotes[1:]),
                              combined_short_wei=sum(t["deficit_wei"] for t in quotes[-2:])))
    at = readiness(auth, terms)
    end = 2880*30
    # Include the common prefix so the 324 and 328 options share one observation window.
    finalized = [(readiness(r, terms)+terms.finality_s, r["epoch"]*240) for r in rows]
    return dict(predecessor=before["epoch"], prepared=auth["epoch"], activation=following["epoch"],
                direct_gas=auth["gas"], duplicate_gas=auth["lossGas"], bytes=auth["size"],
                next_direct_gas=following["gas"], next_duplicate_gas=following["lossGas"],
                full_path=stats(rows), preparation_age_s=at-auth["epoch"]*240,
                previous_age_s=at-before["epoch"]*240,
                old_age_when_replaced_s=readiness(following, terms)-auth["epoch"]*240,
                remaining_after_inclusion_s=end-at, remaining_after_finality_s=end-at-terms.finality_s,
                later_prepared_epochs=[e for e in candidates if e > auth["epoch"]],
                service=[dict(lifetime_s=ttl, **coverage(finalized, 2632*30, 2928*30, ttl,
                                                         terms.application_s)) for ttl in lifetimes],
                cases=cases)


def study(directory, data, candidates, terms, wrapper, prices, losses, lifetimes):
    results = []
    for (prior, prepared), digest in ROUTES.items():
        report = json.loads(sealed(directory / f"routes-{prior}-{prepared}.json", digest))
        rows = verify(data, prior, prepared, report)
        result = compare(rows, candidates, terms, wrapper, prices, losses, lifetimes)
        result["sha256"] = digest
        results.append(result)
    return results
