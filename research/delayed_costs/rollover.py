"""Sealed first rollover. Keep protocol age, local execution and modeled fees separate."""

from collections import Counter
import json

from .inputs import check, sealed
from .model import (annual, charge, coverage, decisions, duplicate, INTERVALS, offer, paid_windows,
                    readiness, stats)

NATIVE = "03e7ca0a7f6edd218d0d71ed118d8f1ec8fe6d3c9177ff113e87d88334f91b75"
OBSERVER = "041cbb9202d6b694afd646cea84986750d6685545cd3115fc241c01849b2ba2d"


def validate(data, native_file, observer_file, records_sha, timeline_sha):
    native = json.loads(sealed(native_file, NATIVE))
    observed = json.loads(sealed(observer_file, OBSERVER))
    rows = data["updates"]
    check(native["historySha256"] == observed["history"]
          and native["pin"] == observed["pin"]
          and native["slotMs"] == 30000
          and native["actualSlot"] == observed["through"] == data["through"]
          and native["recordList"] == observed["records"] == records_sha.lower()
          and observed["timeline"] == timeline_sha.lower()
          and observed["firstSlot"] == data["first_slot"]
          and observed["transactions"] == len(rows)
          and observed["gas"] == sum(t["gas"] for t in rows)
          and observed["calldata"] == sum(t["size"] for t in rows)
          and observed["lastEpoch"] == rows[-1]["epoch"]
          and observed["endpoint"] == rows[-1]["end"]
          and observed["observed"] == rows[-1]["observedSlot"], "different rollover")
    events = [dict(day=r["authorizes"], e=r["epoch"], firstFinal=r["targetEpoch"]*8,
                   gas=r["gas"], observed=r["observedSlot"], root=r["root"], slot=r["epoch"]*8,
                   support=r["supportSlot"], t=r["targetEpoch"]) for r in rows if "authorizes" in r]
    check(observed["authorizes"] == events, "missing roster transition")
    return observed


def validate_rosters(rows, evidence):
    """Link decoded roster fields back to the states the local verifier actually accepted."""
    from tools.r19.native_relay import keccak, raw, state

    candidates = []
    roster = None
    for tx in rows:
        if tx["epoch"] < 328:
            continue
        selected = json.loads((evidence / f'{tx["end"]}.json').read_bytes())
        check(selected["root"] == tx["root"] and selected["height"] == tx["end"]
              and keccak(raw(selected["state"])) == raw(tx["state"]), "different selected state")
        fields = state(selected["state"])
        if tx["epoch"] < 360:
            if fields[12] != bytes(32):
                roster = roster or fields[12]
                check(fields[12] == roster, "different prepared roster")
                candidates.append(tx["epoch"])
        else:
            check(roster and fields[11] == roster, "different activated roster")
    check(candidates and candidates[0] == 331, "unexpected preparation")
    return dict(prepared=candidates, roster=roster.hex())


def spread(values):
    ordered = sorted(values)
    n = len(ordered)
    if not n:
        return None
    return dict(min=ordered[0], p50=ordered[(n-1)//2], p95=ordered[(95*n-1)//100], max=ordered[-1])


def lag(row):
    times = row["clocks"]
    check(times["captured"] <= times["build"] <= times["ready"] <= times["receiptChecked"],
          "unordered host times")
    return times["receiptChecked"] - times["captured"]


def stamp_ms(row):
    return row["epoch"] * 240_000


def arrival_ms(row):
    # Project measured capture-to-receipt latency onto the captured slot.
    return row["observedSlot"] * 30000 + lag(row)


def report(rows):
    counts = stats(rows)
    claims = [r["claimEstimate"] for r in rows if "claimEstimate" in r]
    times = [r["clocks"]["receiptChecked"] for r in rows]
    check(times == sorted(times), "receipt order")
    counts.update(first=rows[0]["epoch"], last=rows[-1]["epoch"], verified_queries=len(claims),
                  query_estimate_gas=spread(claims), duplicate_floor_gas=sum(map(duplicate, rows)),
                  observed_age_s=dict(Counter((r["observedSlot"]-r["epoch"]*8)*30 for r in rows)),
                  support_to_capture_s=spread((r["observedSlot"]-r["supportSlot"])*30 for r in rows),
                  capture_to_receipt_ms=spread(map(lag, rows)),
                  age_at_receipt_proxy_ms=spread(arrival_ms(r)-stamp_ms(r) for r in rows),
                  receipt_spacing_ms=spread(b-a for a, b in zip(times, times[1:])),
                  host_elapsed_ms=times[-1]-rows[0]["clocks"]["captured"])
    return counts


def split(rows, start):
    # Classify by first possible support. Backlog can drain over several captured tips.
    n = sum(r["supportSlot"] <= start for r in rows)
    check(0 < n < len(rows) and all(r["supportSlot"] <= start for r in rows[:n]), "different backlog")
    return rows[:n], rows[n:]


def stale(rows, start, end, terms, lifetime):
    arrivals = [(arrival_ms(r), stamp_ms(r)) for r in rows]
    check(all(a <= b for (a, _), (b, _) in zip(arrivals, arrivals[1:])), "slot projection reversed")
    ttl = lifetime * 1000
    reserve = terms.application_s * 1000
    usable = coverage(arrivals, start, end, ttl, reserve)
    gaps = []
    for a, b in zip(rows, rows[1:]):
        left = max(start, arrival_ms(a), stamp_ms(a) + ttl - reserve)
        right = min(end, arrival_ms(b))
        if left < right:
            gaps.append(dict(after=a["epoch"], before=b["epoch"], start_ms=left, end_ms=right,
                             stale_ms=right-left))
    return dict(lifetime_s=lifetime, usable_ms=usable["seconds"], longest_gap_ms=usable["longest_gap"],
                horizon_ms=end-start, gaps=gaps)


def phase(tx, previous, terms, price, losses, wrapper):
    """Take the actual predecessor as fixed, even if someone delivered it without a subsidy."""
    current = tx["epoch"] * 240
    prior = previous["epoch"] * 240
    at = readiness(tx, terms, observation=True)
    gas, fixed, cost = charge(tx, terms, price, losses, wrapper)
    credit = offer(prior, current, at, terms)
    expiry = current + terms.pay_age_s
    best = offer(prior, current, expiry, terms) if at <= expiry else 0
    return dict(epoch=tx["epoch"], previous=previous["epoch"], age_s=at-current,
                expires_in_s=expiry-at, credit_wei=credit, max_credit_wei=best, required_wei=cost,
                deficit_wei=max(0, cost-credit), immediate_max_price_wei=max(0, credit-fixed)//gas,
                deadline_max_price_wei=max(0, best-fixed)//gas)


def economics(rows, prior, terms, price, losses, wrapper, lifetimes, start, end):
    fixed_path = [phase(t, p, terms, price, losses, wrapper) for t, p in zip(rows, [prior]+rows[:-1])]
    response = decisions(rows, terms, price, losses, wrapper, observation=True, initial_epoch=prior["epoch"])
    response["paid_windows"] = paid_windows(response, terms, start, end, lifetimes)
    # Omit the authorization itself and the first new-day list from the routine pricing sample.
    ordinary = [t for t in rows if not t["required"] and t["epoch"] < 360]
    offers = [p for p in fixed_path if p["credit_wei"]]
    user = len(offers) * terms.topup_wei
    available = sum(p["credit_wei"] for p in offers)
    # Bound additional gas for a later prepared record when the observed
    # authorization was unaffordable. Do not credit an unexecuted replacement.
    later = []
    for q in response["decisions"]:
        if 331 < q["epoch"] < 360 and q["paid_wei"]:
            later.append(dict(epoch=q["epoch"], margin_gas=(q["paid_wei"]-q["required_wei"])//price))
    return dict(price_wei=price, losses=losses, direct_wei=sum(t["gas"] for t in rows)*price,
                duplicate_floor_wei=sum(map(duplicate, rows))*losses*price,
                total_required_wei=sum(p["required_wei"] for p in fixed_path),
                available_wei=available, user_wei=user, routine_wei=available-user,
                later_prepared_margin=later,
                deficit_wei=sum(p["deficit_wei"] for p in fixed_path),
                short=sum(p["deficit_wei"] > 0 for p in fixed_path), path=fixed_path,
                if_only_affordable=response,
                annual_ordinary=[annual(ordinary, terms, price, losses, wrapper, m) for m in INTERVALS])


def study(data, terms, wrapper, prices, losses, lifetimes):
    rows = data["updates"]
    start = data["first_slot"]
    backlog, continuous = split(rows, start)
    # The first newly supported update was captured while draining the queue.
    final_batch = backlog[-1]["observedSlot"]
    steady = [t for t in continuous if t["observedSlot"] > final_batch]
    lo, hi = start * 30, data["through"] * 30
    simulated = [(readiness(r, terms, observation=True), r["epoch"]*240) for r in continuous]
    finalized = [(available+terms.finality_s, stamp) for available, stamp in simulated]
    service = [dict(lifetime_s=ttl,
                    inclusion=coverage(simulated, lo, hi, ttl, terms.application_s),
                    finality=coverage(finalized, lo, hi, ttl, terms.application_s)) for ttl in lifetimes]
    cases = [economics(continuous, backlog[-1], terms, p, n, wrapper, lifetimes, lo, hi)
             for p in prices for n in losses]
    return dict(backlog=report(backlog), continuous=report(continuous), after_queue=report(steady),
                continuous_service=service,
                handoff_intervals=[dict(previous=p["epoch"], current=r["epoch"],
                                        old_age_ms=arrival_ms(r)-stamp_ms(p),
                                        actual_receipt_spacing_ms=r["clocks"]["receiptChecked"]-
                                        p["clocks"]["receiptChecked"],
                                        slot_projection_spacing_ms=arrival_ms(r)-arrival_ms(p))
                                   for p, r in zip(continuous, continuous[1:])],
                host_batches=dict(Counter(r["observedSlot"] for r in backlog)),
                local_projection=[stale(continuous, lo*1000, hi*1000, terms, ttl) for ttl in lifetimes],
                continuous_rows=[dict(epoch=r["epoch"], start_height=r["start"], end_height=r["end"],
                                      capture_slot=r["observedSlot"], support_slot=r["supportSlot"],
                                      native_slot=r["targetEpoch"] * 8, receipt_lag_ms=lag(r),
                                      required=r["required"], age_ms=arrival_ms(r)-stamp_ms(r),
                                      floor_gas=duplicate(r)) for r in continuous],
                cases=cases)
