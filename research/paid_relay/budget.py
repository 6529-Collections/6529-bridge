"""Synthetic UTC service budgets. No exchange rate or fee is a live quote."""
import json

from .emissions import UNIT, PERIOD_DAYS, issued_before, scenario, split, windows
from .latency import report

# Paid publication gas includes the storage record, receipt and preparation.
GAS = {"choice": 5_559_254, "cached": 5_535_452, "range": 6_057_060}
FRESH_TERMINAL_MS = 264_719
FRESH_PROOF = "6957d2644f393fecd192e92a1dace4a15e770f1b7506bb5fac4a2f585474258a"


def durations():
    proof = report()
    indexed_ms = proof["indexed"]["after296"]["measuredMs"]
    fresh = indexed_ms - proof["indexed"]["terminalMs"] + FRESH_TERMINAL_MS
    return {"choice": (indexed_ms + 999) // 1000, "cached": (indexed_ms + 999) // 1000,
            "range": (fresh + 999) // 1000}


def price(day, gwei, usd_e6, seconds, profile):
    quote = scenario(day, gas=GAS[profile], seconds=seconds[profile],
                     gas_price_wei=gwei * 10**9, native_usd_e6=usd_e6)
    return {k: quote[k] for k in ("costUsdE6PerDelivery", "requiredPerDelivery",
                                  "requiredDaily", "requiredBpsBeforeReserveLimit")}


def simulate(*, start, days, rates, seconds, bps=10, native_usd_e6=100_000, cap=60_000*UNIT):
    """Upper issuance path. Six separate opportunities after each full prior settlement.

    Alternative deployments are exclusive. Hold each route fixed over the whole run.
    Assume an auction clears at cost plus markup if funded. No urgent deposits.
    """
    if not rates or not 0 < days <= 10000:
        raise ValueError("empty or out of range")
    result = {}
    for profile in GAS:
        issued = issued_before(start)
        paid = funded = spent = carried = 0
        for i in range(days):
            day = start + i
            allocation = split(day, issued, bps, carried, cap)
            issued += allocation["total"]  # full participation only
            funded += allocation["bridge"]
            carried += allocation["bridge"]
            for j, budget in enumerate(windows(carried)):
                rate = rates[(i * 6 + j) % len(rates)]
                due = price(day, rate, native_usd_e6, seconds, profile)["requiredPerDelivery"]
                if budget >= due:
                    carried -= due
                    spent += due
                    paid += 1
            if not (0 <= carried <= cap and spent + carried == funded):
                raise ValueError("issuance conservation")
        result[profile] = dict(funded=funded, spent=spent, balance=carried, paid=paid, missed=6*days-paid)
    return result


def deadline(seconds, remaining, *, bidding=60, publication=300):
    """Worker estimate given ready inputs. An arrival at expiry is too late."""
    if any(type(v) is not int or v < 0 for v in (seconds, remaining, bidding, publication)):
        raise ValueError("invalid time")
    elapsed = bidding + seconds + publication
    return dict(elapsed=elapsed, fits=elapsed < remaining, slack=remaining - elapsed)


def study():
    seconds = durations()
    return dict(
        scope="USD 3,000 per ETH, 20 percent cost markup. No setup, native fees or failed attempts.",
        gas=GAS, seconds=seconds, terminalMs=FRESH_TERMINAL_MS, proofSha256=FRESH_PROOF,
        timing={k: {p: deadline(s, remaining) for p, s in seconds.items()}
                for k, remaining in (("fresh", 14400), ("scheduled304", 4800), ("urgent304", 2399))},
        dayZero={str(g): {p: price(0, g, 100_000, seconds, p) for p in GAS} for g in (1, 5, 20, 50)},
        tokenSensitivity={str(cents): {p: price(0, 1, cents * 10_000, seconds, p)
                                       for p in GAS} for cents in (1, 10, 100)},
        years={str(year): {p: price(PERIOD_DAYS * year // 4, 1, 100_000, seconds, p)
                           for p in GAS} for year in (0, 4, 8, 16, 32)},
        service={key: simulate(start=0, days=365, rates=rates, seconds=seconds)
                 for key, rates in (("ordinary", [1]), ("mixed", [1, 1, 1, 1, 5, 20]),
                                    ("high", [20]), ("expensive", [50]))})


if __name__ == "__main__":
    print(json.dumps(study(), indent=2))
