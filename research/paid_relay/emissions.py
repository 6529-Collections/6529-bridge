"""Hypothetical bridge share of existing daily issuance. No live prices or accelerated fees."""
import argparse
from functools import cache
import json


UNIT = 10**18
SUPPLY_CAP = 21_000_000_000 * UNIT
R0 = 8_975_396 * UNIT
RHO = 18_437_994_398_145_588_903
PERIOD_DAYS = 1_461
HALVINGS = 8
TAIL = R0 >> HALVINGS
TAIL_FROM_DAY = HALVINGS * PERIOD_DAYS
PROPOSER_BPS = 5_000
BPS = 10_000
HOURLY_USD_E6 = 5_542_000
DELIVERIES = 6
YEARS = (0, 1, 4, 8, 16, 32, 200, 201)


def _integer(value, name, low=0, high=2**128 - 1):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} must be an integer in [{low}, {high}]")


@cache
def _prefix():
    # chain-econ daily.rs, issuance rule 1. Restart from the exact halving
    # at each period boundary. Discard fractional base units at every day.
    cumulative = [0]
    for period in range(HALVINGS):
        amount = R0 >> period
        for _ in range(PERIOD_DAYS):
            cumulative.append(cumulative[-1] + amount)
            amount = amount * RHO >> 64
    return tuple(cumulative)


def day_issuance(day: int) -> int:
    """Uncapped amount, with issuance start indexed at zero."""
    _integer(day, "day", high=2**32 - 1)
    if day >= TAIL_FROM_DAY:
        return TAIL
    curve = _prefix()
    return curve[day + 1] - curve[day]


def issued_before(day: int) -> int:
    """Upper path from zero, assuming the full daily amounts were issued."""
    _integer(day, "day", high=2**32 - 1)
    total = _prefix()[min(day, TAIL_FROM_DAY)] + max(0, day - TAIL_FROM_DAY) * TAIL
    return min(SUPPLY_CAP, total)


def split(day: int, issued: int, bps: int, held: int, limit: int) -> dict:
    """Divert at most the available capacity. The remaining issue follows the native split."""
    _integer(issued, "issued")
    _integer(bps, "bps", high=BPS)
    _integer(held, "held")
    _integer(limit, "limit")
    total = min(day_issuance(day), max(0, SUPPLY_CAP - issued))
    bridge = min(total * bps // BPS, max(0, limit - held))
    proposer = (total - bridge) * PROPOSER_BPS // BPS
    return dict(bridge=bridge, proposer=proposer, voter=total - bridge - proposer, total=total)


def windows(free):
    """Split the free balance once per UTC service day, earliest remainder first."""
    _integer(free, "free")
    whole, rem = divmod(free, DELIVERIES)
    return tuple(whole + (i < rem) for i in range(DELIVERIES))


def _ceil(n, d):
    return (n + d - 1) // d


def scenario(day: int, *, gas: int, seconds=8072, gas_price_wei=10**9, eth_usd_e6=3_000_000_000,
             native_usd_e6=100_000, margin_bps=2_000, bps=None, held=0, limit=SUPPLY_CAP, issued=None):
    """Six identical successful deliveries, charging one proof and one all-in gas bill each.

    Prices are millionths of a dollar per coin. Margin is markup on cost.
    Each delivery rounds up to one native base unit. Display rounding of
    the dollar figures does not feed back into budgeting.
    """
    _integer(gas, "gas", low=1)
    _integer(seconds, "seconds", low=1)
    _integer(gas_price_wei, "gas_price_wei")
    _integer(eth_usd_e6, "eth_usd_e6", low=1)
    _integer(native_usd_e6, "native_usd_e6", low=1)
    _integer(margin_bps, "margin_bps")
    if issued is None:
        issued = issued_before(day)
    total = split(day, issued, 0, held, limit)["total"]
    billed = max(60, seconds)
    gas_wei = gas * gas_price_wei
    cost = gas_wei * eth_usd_e6 * 3600 + billed * HOURLY_USD_E6 * UNIT
    per_delivery = _ceil(cost * (BPS + margin_bps), 3600 * BPS * native_usd_e6)
    daily = per_delivery * DELIVERIES
    required = _ceil(daily * BPS, total) if total else None
    if bps is None:
        bps = min(BPS, required) if required is not None else 0
    allocation = split(day, issued, bps, held, limit)
    return dict(
        day=day, issuedBefore=issued, gasPerDelivery=gas, gasPriceWei=gas_price_wei,
        ethUsdE6=eth_usd_e6, nativeUsdE6=native_usd_e6, markupBps=margin_bps,
        proofSeconds=seconds, billedSeconds=billed, gasWeiPerDelivery=gas_wei,
        costUsdE6PerDelivery=_ceil(cost, 3600 * UNIT), requiredPerDelivery=per_delivery,
        requiredDaily=daily, requiredBpsBeforeReserveLimit=required,
        selectedBps=bps, held=held, limit=limit, allocation=allocation,
        shortfallFromNewIssue=max(0, daily - allocation["bridge"]),
        fullDeliveriesFromNewIssue=min(DELIVERIES, allocation["bridge"] // per_delivery),
        fitsOneSerialWorker=seconds * DELIVERIES <= 86400,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gas", type=int, required=True, help="total gas per successful delivery")
    parser.add_argument("--seconds", type=int, default=8072, help="proof seconds per delivery")
    parser.add_argument("--gas-price-wei", type=int, default=10**9)
    parser.add_argument("--eth-usd-e6", type=int, default=3_000_000_000)
    parser.add_argument("--native-usd-e6", type=int, default=100_000)
    parser.add_argument("--margin-bps", type=int, default=2_000, help="markup on cost")
    parser.add_argument("--bps", type=int, help="fixed share instead of minimum whole bps up to 100%")
    parser.add_argument("--held", type=int, default=0, help="reserve balance in native base units")
    parser.add_argument("--limit", type=int, default=SUPPLY_CAP, help="absolute reserve limit in base units")
    args = vars(parser.parse_args())
    try:
        rows = [dict(year=year, **scenario(year * PERIOD_DAYS // 4, **args)) for year in YEARS]
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(dict(
        scope="Hypothetical. Independent days with full prior issuance. No accelerated fees or live quotes.",
        nativeBaseUnitsPerCoin=UNIT, deliveriesPerDay=DELIVERIES, hourlyUsdE6=HOURLY_USD_E6, rows=rows,
    ), indent=2))


if __name__ == "__main__":
    main()
