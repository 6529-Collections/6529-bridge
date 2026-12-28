"""Project isolated BLS receipt costs. No cross-day link was executed."""

import json
from hashlib import sha256

from . import INPUT

PIN = "7ec82aa45e10810356b8886d5cce8868d4e506cec84c9a5bd2a9527c9c8bf237"
MINUTES = (15, 30, 60, 240, 1440)
GWEI = (1, 5, 10)
DAYS = 365
ATTEMPT_WEI = 10**14  # Illustrative off-chain cost per delivery attempt.
ETH = 10**18


def load(path=INPUT):
    data = json.loads(path.read_bytes())
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    if sha256(encoded).hexdigest() != PIN:
        raise ValueError("unexpected receipt inputs")
    return data


def components(calls):
    def total(*names):
        chosen = [calls[key] for key in names if key in calls]
        return {
            "transactions": sum(c[0] for c in chosen),
            "gas": sum(c[1] for c in chosen),
            "bytes": sum(c[2] for c in chosen),
            "peakGas": max(c[3] for c in chosen),
        }

    shared = ("factory", "openings")
    installation = ("link", "roster", "points")
    refresh = ("draw", "prepare", "votes", "advance")
    return {
        "shared": total(*shared),
        "installation": total(*installation),
        "ballots": total("prepare", "votes"),
        "refresh": total(*refresh),
        "firstOfDay": total(*installation, *refresh),
        "cold": total(*shared, *installation, *refresh),
        "duplicate": total("repeat"),
        "readerWithQuery": total("reader", "query"),
    }


def eth(wei):
    whole, fraction = divmod(wei, ETH)
    return f"{whole}.{fraction:018d}"


def costs(gas, jobs, duplicate):
    """One direct winner. A racing loser shares all successful on-chain prep."""
    result = {}
    for price in GWEI:
        wei = price * 10**9
        winner = gas * wei + jobs * ATTEMPT_WEI
        loser = jobs * (duplicate * wei + ATTEMPT_WEI)
        result[str(price)] = {"directETH": eth(winner), "raceETH": eth(winner + loser)}
    return result


def annual(summary, pages_gas, minutes):
    jobs = DAYS * (1440 // minutes)
    shared = summary["shared"]["gas"]
    install = summary["installation"]["gas"]
    refresh = summary["refresh"]["gas"]
    duplicate = summary["duplicate"]["gas"]
    daily = shared + DAYS * install + jobs * refresh
    scenarios = {
        "daily": daily,
        "dailyExtraOldLink": daily + (DAYS - 1) * refresh,
        "dailyKeepPoints": daily - (DAYS - 1) * pages_gas,
        "singleInstall": shared + install + jobs * refresh,
        "coldEach": jobs * summary["cold"]["gas"],
    }
    result = {}
    for name, gas in scenarios.items():
        attempts = jobs + (DAYS - 1 if name == "dailyExtraOldLink" else 0)
        result[name] = {
            "links": attempts,
            "gas": gas,
            "byGwei": costs(gas, attempts, duplicate),
        }
    return result


def recovery(summary, days):
    """Gap crossing N day boundaries, with a previously loaded first roster."""
    daily = days * summary["firstOfDay"]["gas"]
    return {
        "nextAlreadyAuthorizedGas": daily,
        "needsOldTailGas": daily + summary["refresh"]["gas"],
    }


def crossover(original, alternative, *, shared):
    # First N with setup_alt + N*refresh_alt <= setup_unit + N*refresh_unit.
    def setup(s):
        return s["installation"]["gas"] + (s["shared"]["gas"] if shared else 0)

    premium = setup(alternative) - setup(original)
    saving = original["refresh"]["gas"] - alternative["refresh"]["gas"]
    if premium <= 0:
        return 1
    return (premium + saving - 1) // saving if saving > 0 else None


def compare(data):
    output = {"inputsSha256": PIN, "days": DAYS, "attemptWei": ATTEMPT_WEI, "sizes": {}}
    for size, archive in data.items():
        runs = archive["runs"]
        unit = components(runs["UnitVote"]["calls"])
        result = {}
        for name, run in runs.items():
            calls = run["calls"]
            summary = components(calls)
            pages = calls["points"][1] if "points" in calls else 0
            entry = {
                "measuredComponents": summary,
                "gapWork": {str(d): recovery(summary, d) for d in (1, 7, 30, 365)},
                "annualByMinutes": {str(m): annual(summary, pages, m) for m in MINUTES},
            }
            if name != "UnitVote":
                entry["breakEvenCold"] = crossover(unit, summary, shared=True)
                entry["breakEvenNewDay"] = crossover(unit, summary, shared=False)
            result[name] = entry
        output["sizes"][size] = result
    return output
