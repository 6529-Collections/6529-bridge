"""Replay receipt prices and synthetic service budgets. No installation or failed calls in bids."""
import json

from research.indexed.compile_lab import check, verified
from research.indexed.state_machine import SLOT
from .earlier21 import SERVICE, SUPPORT
from .native_market import DAY, PERIOD
from .budget import GAS
from .emissions import BPS, DELIVERIES, UNIT, day_issuance, scenario, split, windows
from .rolling import SERVICE_LIMIT
from .timing21 import EVIDENCE, SHA, RECEIPTS, RECEIPTS_SHA, REPEAT, REPEAT_SHA


def measured():
    data = json.loads(verified(RECEIPTS, RECEIPTS_SHA))
    times = {}
    for name, path, pin in (("cold", EVIDENCE, SHA), ("returning", REPEAT, REPEAT_SHA)):
        run = json.loads(verified(path, pin))
        times[name] = run["update"]["readyElapsedUs"]
        for r in data.values():
            receipt = r["runs"][name]
            if "paidGas" in receipt:
                check(receipt["proofSha256"] == run["proofSha256"], "different proof")
    return {2 ** (r["depth"] - 9): r for r in data.values()}, times


def profiles(data):
    return {pages: (r["setupGas"] + r["initialGas"], r["runs"]["returning"]["paidGas"])
            for pages, r in data.items() if "paidGas" in r["runs"]["cold"]}


def cheapest(costs, count):
    return min((setup + count * gas, pages) for pages, (setup, gas) in costs.items())


def switches(costs):
    # The ordering can change only across a pairwise intersection.
    points = {1}
    for a, b in costs.values():
        for c, d in costs.values():
            if b > d and c >= a:
                points.add((c - a) // (b - d) + 1)
    best = None
    for count in sorted(points):
        _, pages = cheapest(costs, count)
        if pages != best:
            yield count, pages
            best = pages


def price(gas, seconds, gwei):
    return scenario(0, gas=gas, seconds=seconds, gas_price_wei=gwei * 10**9)["requiredPerDelivery"]


def annual(due, *, eligible=(True,) * DELIVERIES, bps=10):
    """Original reserve for 365 settlements. An ineligible opening makes no bid."""
    issued = reserve = count = 0
    for day in range(365):
        row = split(day, issued, bps, reserve, 60_000 * UNIT)
        issued += row["total"]
        reserve += row["bridge"]
        for available, budget in zip(eligible, windows(reserve), strict=True):
            if available and due <= budget:
                reserve -= due
                count += 1
    return count


def rolling_year(due, bps):
    """Full blocks, no prior reserve, constant price, instant release after delivery."""
    count = 0
    for day in range(365):
        used = 0
        maximum = day_issuance(day) * bps // BPS
        for i in range(1, DELIVERIES + 1):
            prior = (i * PERIOD - SERVICE + SUPPORT) // SLOT
            accrued = maximum * prior // (DAY // SLOT)
            if due <= min(SERVICE_LIMIT, accrued - used):
                used += due
                count += 1
    return count


def minimum_share(due):
    # Under full occupancy the first opening has the smallest fraction per
    # job. The last day has the lowest gross issuance in this study.
    if due > SERVICE_LIMIT:
        return None
    prior = (PERIOD - SERVICE + SUPPORT) // SLOT
    gross = day_issuance(364)
    total = (due * (DAY // SLOT) + prior - 1) // prior
    return (total * BPS + gross - 1) // gross


def report():
    data, times = measured()
    costs = profiles(data)
    gas, seconds = costs[16][1], (times["returning"] + 999_999) // 1_000_000
    day_zero = min(windows(split(0, 0, 10, 0, 60_000 * UNIT)["bridge"]))
    # Fixed illustrative prices, linear in whole wei of gas price.
    base = scenario(0, gas=gas, seconds=seconds, gas_price_wei=0)["requiredPerDelivery"]
    slope = scenario(0, gas=gas, seconds=seconds, gas_price_wei=1)["requiredPerDelivery"] - base
    return {
        "firstUpdateToPages": dict(switches(costs)),
        "rolling": {g: {
            "minimumBpsAllOpenings": minimum_share(price(gas, seconds, g)),
            "paidByBps": {bps: rolling_year(price(gas, seconds, g), bps)
                          for bps in (10, 25, 40, 100)},
        } for g in (1, 5, 20, 50)},
        "dayZeroMaxGasPriceWei": (day_zero - base) // slope,
        "dailyReserve": {g: {
            "returning": annual(price(gas, seconds, g)),
            "cached": annual(price(GAS["cached"], 8072, g)),
            "returningWithoutMidnight": annual(price(gas, seconds, g), eligible=(False,) + (True,) * 5),
        } for g in (1, 5, 20, 50)},
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
