"""Check the separate age budgets for inclusion, finality and completed state checks."""

from reader.codec import check
from research.stock_refresh.producer import START
from research.stock_refresh.replay import BLOCK_SECONDS, FINALITY_MS, MIDNIGHT

# Sepolia observation, from the timestamp of the record block. Neither is a maximum.
CHECKED_MS = 1_073_141
LIMIT_MS = 30 * 60_000
LAGS = (12, 24, 36, 60)


def age(support_slot, native_ms, included_s):
    check(
        all(type(x) is int for x in (support_slot, native_ms, included_s)),
        "expected integer clocks",
    )
    support_ms = (MIDNIGHT + (support_slot - START) * 30) * 1000
    wait_ms = included_s * 1000 - support_ms
    check(
        support_ms - native_ms == 720_000 and wait_ms >= BLOCK_SECONDS * 1000,
        "wrong native or inclusion window",
    )
    at_receipt = included_s * 1000 - native_ms
    at_finality = at_receipt + FINALITY_MS
    at_observation = at_receipt + CHECKED_MS
    return {
        "waitMs": wait_ms,
        "receiptMs": at_receipt,
        "finalityMs": at_finality,
        "checkedMs": at_observation,
        "finalityHeadroomMs": LIMIT_MS - at_finality,
        "checkedHeadroomMs": LIMIT_MS - at_observation,
        "fitsFinality": at_finality <= LIMIT_MS,
        "fitsChecked": at_observation <= LIMIT_MS,
    }


def clocks(epoch, support, native_ms):
    check(
        type(epoch) is int
        and type(support) is int
        and epoch * 8 + 24 == support
        and support in (START + 24, START + 48, START + 72),
        "unsupported epoch",
    )
    return [
        age(support, native_ms, MIDNIGHT + (support - START) * 30 + lag) for lag in LAGS
    ]
