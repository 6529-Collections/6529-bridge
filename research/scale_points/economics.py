"""Gas and calldata projections from matched vote-only receipts on one local chain."""

from finality.codec import check
from tools.r19 import scale_vote

from . import measure, rollover

SPACED = (1, 4, 12, 24, 96)
EPOCHS = 360


def summarize(receipts):
    return dict(transactions=len(receipts), gas=sum(r["gas"] for r in receipts),
                bytes=sum(r["size"] for r in receipts), peakGas=max(r["gas"] for r in receipts),
                peakBytes=max(r["size"] for r in receipts))


def project(baseline, cached):
    """Inputs are (constructor + setup, cost of all nine, cost of duties 64..71)."""
    setup_a, nine_a, eight_a = baseline
    setup_b, nine_b, eight_b = cached
    premium = setup_b - setup_a
    saved_nine, saved_eight = nine_a - nine_b, eight_a - eight_b

    def needed(delta, saving):
        if delta <= 0:
            return 0
        return None if saving <= 0 else (delta + saving - 1) // saving

    sparse = needed(premium - saved_nine, saved_nine)
    dense = needed(premium - saved_nine, saved_eight)

    def cadence(steps, overlap):
        a = setup_a + nine_a + (steps - 1) * (eight_a if overlap else nine_a)
        b = setup_b + nine_b + (steps - 1) * (eight_b if overlap else nine_b)
        return dict(checkpoints=steps, ballots=9 + (steps - 1) * (8 if overlap else 9),
                    baseline=a, cached=b, saving=a-b)

    return dict(setupDelta=premium, nineSaving=saved_nine, eightSaving=saved_eight,
                spacedBreakEven=None if sparse is None else 1+sparse,
                consecutiveBreakEven=None if dense is None else 1+dense,
                spaced=[cadence(k, False) for k in SPACED], continuous=cadence(EPOCHS, True))


def compare(receipts, *, full):
    def select(*actions):
        return [r for r in receipts if r["action"] in actions]

    def cost(name):
        setup = select(name + ".constructor", name + ".append")
        votes = select(name + ".prepare", name + ".verify")
        checks = select(name + ".verify")
        return dict(setup=summarize(setup), ballots=summarize(votes),
                    after63=summarize([r for r in votes if r["slot"] != 63]),
                    items=[(r["slot"], r["digest"], r["itemHash"], r["participants"]) for r in checks])

    baseline, cached = map(cost, (scale_vote.NAME, measure.NAME))
    items = baseline.pop("items")
    check(items == cached.pop("items"), "different verified ballots")
    if full:
        check([v[0] for v in items] == list(scale_vote.DUTIES), "missing verified ballots")
    check(all(r["accepted"] and r["gas"] <= 16_000_000 and r["size"] <= 130_000 for r in receipts),
          "unexpected transaction result or size")
    result = dict(baseline=baseline, cached=cached,
                  pointPages=summarize(select(measure.NAME + ".append")),
                  commonRoster=summarize(select("UnitRoster.constructor", "UnitRoster.append", "UnitRoster.prepare")))
    scans = [r for r in select(rollover.NAME + ".append") if not r["changedKey"]]
    plain = summarize([r for r in scans if not r["reuse"]])
    reuse = summarize([r for r in scans if r["reuse"]])
    check(plain["transactions"] == reuse["transactions"] > 0 and plain["bytes"] == reuse["bytes"],
          "unmatched rollover calls")
    install = summarize(select(rollover.NAME + ".constructor"))
    extra = reuse["gas"] - plain["gas"]
    result["rollover"] = dict(helper=install, metadata=plain, matched=reuse, incrementalGas=extra,
                              avoidedPageGas=result["pointPages"]["gas"] - extra)
    if full:
        for unit in ("gas", "bytes"):
            result[unit] = project(*[
                (costs["setup"][unit], costs["ballots"][unit], costs["after63"][unit])
                for costs in (baseline, cached)
            ])
    return result
