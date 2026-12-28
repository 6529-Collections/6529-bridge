"""Direct checkpoint costs, roster transitions and signature sizes."""

import argparse
import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from .native_budget import measurements

YEAR = 365
ETH = 10**18
EPOCH_S = 2400
AGE_MS = 8_400_000
INTERVALS = (15, 30, 60, 240, 1440)
PRICES = (10**8, 10**9, 5 * 10**9, 10**10, 50 * 10**9)
PREPARATION = ETH // 10_000  # Example invoice for one attempt, not an observed price.
WITHDRAW, FUND = 50460, 47265
RAW_GAS, RAW_BYTES, RAW_SLOTS = 3_199_455_923, 11_444_688, 4930
REPLAY_SHA = "a407a356043132a68613aef74855440890308a820ffe06a6d569fc387515dcd1"


@dataclass(frozen=True)
class Cost:
    direct: int
    calldata: int
    paid: int
    stale: int


# Historical gas samples for the stock clock projection. Same-day h1927 is the more expensive of
# two loaded-list samples. The four day samples each span exactly 288 slots.
SAME = Cost(6_654_054, 36580, 6_738_508, 1_114_480)
DAYS = {
    2279: Cost(8_209_256, 39524, 8_294_709, 1_207_850),
    2567: Cost(8_208_310, 39492, 8_293_752, 1_206_270),
    2855: Cost(8_208_647, 39396, 8_294_056, 1_203_030),
    3143: Cost(8_214_172, 39588, 8_299_647, 1_209_450),
}


def ceil_div(n, d):
    return (n + d - 1) // d


def daily(field):
    return ceil_div(sum(getattr(c, field) for c in DAYS.values()), len(DAYS))


CROSS = Cost(*(daily(field) for field in ("direct", "calldata", "paid", "stale")))

def duties(keys):
    """Prospective one-vote duty per eligible key. No native SHS activation.

    Current VoteItem has a 96-byte signature inside 254 fixed bytes plus
    two bytes per covered member. Assume all eight slots are nonempty and
    voters per slot agree on a single message. SHS projections count one
    2,264-byte signature per key. No aggregation or extra safety threshold.
    """
    if type(keys) is not int or not 8 <= keys <= 13796:
        raise ValueError("expected eight nonempty slots within the native cap")
    peak = ceil_div(keys, 8)
    signatures = 2264 * keys
    return {
        "keys": keys,
        "peak_voters": peak,
        "bls_epoch_vote_items_bytes": 8 * 254 + 2 * keys,
        "bls_peak_vote_item_bytes": 254 + 2 * peak,
        "shs_epoch_signatures_bytes": signatures,
        "shs_peak_signatures_bytes": 2264 * peak,
        "shs_epoch_plus_two_header_duties_per_slot_bytes": signatures + 16 * 2264,
        "shs_raw_signature_zero_floor": 21000 + 10 * signatures,
        "shs_separate_calls_calldata": 2628 * keys,
        "shs_separate_calls_gas_low": 117300 * keys,
        "shs_separate_calls_gas_high": 117840 * keys,
    }


def check_replay(path):
    """Verify the retained reference report before using the frozen rates."""
    data = path.read_bytes()
    if sha256(data).hexdigest() != REPLAY_SHA:
        raise ValueError("unexpected reference replay")
    report = json.loads(data)
    _, checked = measurements(report)
    size = sum(r["size"] for r in report["receipts"][2:])
    if (checked["relay_gas"] + checked["roster_gas"], size, checked["slots"]) != (
        RAW_GAS,
        RAW_BYTES,
        RAW_SLOTS,
    ):
        raise ValueError("replay costs differ")
    return checked


def recovery(days):
    """Repeat the reference rate or the four-day mean, excluding deployment."""
    if type(days) is not int or days <= 0:
        raise ValueError("invalid recovery days")
    return {
        "days": days,
        "replay_gas": ceil_div(RAW_GAS * 288 * days, RAW_SLOTS),
        "replay_bytes": ceil_div(RAW_BYTES * 288 * days, RAW_SLOTS),
        "repeated_day_gas": CROSS.direct * days,
        "repeated_day_bytes": CROSS.calldata * days,
    }


def opportunities(minutes):
    """Align requests to the first eligible source epoch after each requested time.

    Use last day's final eligible checkpoint as the phase. The next day has
    indices 0 through 33. Two later checkpoints would need a witness from
    outside their authority day. Requests waiting on one result coalesce.
    """
    if minutes not in INTERVALS:
        raise ValueError("unsupported interval")
    due = range(minutes, 1441, minutes)
    selected = sorted({max(0, ceil_div(i * 60, EPOCH_S) - 3) for i in due})
    previous = -3
    for epoch in selected:
        yield epoch - previous, CROSS if epoch == 33 else SAME
        previous = epoch


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, help="Check the retained reference receipt report")
    args = parser.parse_args()
    if args.replay:
        check_replay(args.replay)
    print(json.dumps({
        "prospective_duties": [duties(n) for n in (1000, 2000, 4096, 13796)],
        "recovery": [recovery(days) for days in (1, 30, YEAR)],
        "updates_per_day": {m: len(list(opportunities(m))) for m in INTERVALS},
    }, indent=2))
