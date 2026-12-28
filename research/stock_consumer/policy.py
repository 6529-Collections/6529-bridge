"""Separate native checkpoint freshness, the applied daily cut and identity binding."""

from reader.codec import check

DAY_MS = 86_400_000
MAX_AGE = 30 * 60 * 1000


def screen(now_ms, native_ms, cycle, wallet_tdh, minimum, max_days, age_limit=MAX_AGE):
    """Local example accepting equality at both limits. Invalid evidence is an error."""
    check(
        all(
            type(x) is int
            for x in (
                now_ms,
                native_ms,
                cycle,
                wallet_tdh,
                minimum,
                max_days,
                age_limit,
            )
        ),
        "integer inputs required",
    )
    check(
        0 < native_ms <= now_ms and 0 < cycle <= native_ms // DAY_MS,
        "checkpoint or cycle in the future",
    )
    check(
        max_days >= 0 and age_limit > 0 and minimum > 0 and wallet_tdh >= 0,
        "invalid limit or TDH",
    )
    age = now_ms - native_ms
    lag = native_ms // DAY_MS - cycle
    return {
        "ageMs": age,
        "cycleLag": lag,
        "meetsAge": age <= age_limit,
        "meetsCycle": lag <= max_days,
        "meetsMinimum": wallet_tdh >= minimum,
        "allowed": age <= age_limit and lag <= max_days and wallet_tdh >= minimum,
    }


def evaluate(observation, published_s, timing):
    """These are hypothetical application decisions independent of consensus."""
    native_ms = observation["nativeMs"]
    args = (native_ms, observation["day"], observation["walletTDH"])
    now = published_s * 1000
    check(timing["receiptMs"] == now - native_ms, "receipt age mismatch")
    out = {}
    for name in ("receipt", "finality", "checked"):
        clock = native_ms + timing[name + "Ms"]
        check(clock >= now, "observation before publication")
        out[name] = screen(clock, *args, 1, 1)
    out["requiresSameDay"] = screen(now, *args, 1, 0)
    out["requiresTwo"] = screen(now, *args, 2, 1)
    return out
