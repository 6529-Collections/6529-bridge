"""Offline thought experiment. All inputs stand in for independently verified facts."""

import json
from dataclasses import asdict, dataclass, replace


@dataclass(frozen=True)
class Checkpoint:
    epoch: int
    version: int
    cohort: str
    root: str
    source_time: int


@dataclass(frozen=True)
class Evidence:
    checkpoint: Checkpoint
    classical: frozenset[str]
    pq: frozenset[str]


@dataclass(frozen=True)
class Reading:
    status: str
    weight: int
    total: int


# Synthetic TDH, independent of signatures received. The two rosters have
# different members and weights. Enrollment takes effect at the stated epoch.
COHORTS = {"first": {"A": 40, "B": 35, "C": 25, "D": 20},
           "next": {"A": 40, "B": 30, "C": 10, "E": 40}}
ENROLLED_FROM = {"A": 1, "B": 1, "C": 2, "E": 5}
SCHEDULE = {1: (1, "first"), 2: (2, "first"), 3: (2, "next"),
            4: (3, "next"), 5: (3, "next")}
MAX_AGE = 180


def read(epoch: int, now: int, tip: Checkpoint | None, work: Evidence | None) -> Reading:
    """Recompute at consumption. A missing verified history is represented by no tip."""
    if type(epoch) is not int or epoch not in SCHEDULE:
        return Reading("unknown_policy", 0, 0)
    version, cohort = SCHEDULE[epoch]
    weights = COHORTS[cohort]
    total = sum(weights.values())
    if tip is None or work is None:
        return Reading("unavailable", 0, total)
    if (tip.epoch, tip.version, tip.cohort) != (epoch, version, cohort):
        return Reading("wrong_schedule", 0, total)
    if tip != work.checkpoint:
        return Reading("superseded", 0, total)
    if type(now) is not int or type(tip.source_time) is not int or not (
            0 <= tip.source_time <= now <= tip.source_time + MAX_AGE):
        return Reading("outside_window", 0, total)

    enrolled = {seat for seat, start in ENROLLED_FROM.items() if start <= epoch}
    if version == 1:  # Enrollment is voluntary. No PQ label for these readings.
        seats = work.classical
        status = "provisional"
    elif version == 2:  # Same seat must supply both observations.
        seats = work.classical & work.pq & enrolled
        status = "paired"
    elif version == 3:  # Classical observations no longer carry any weight.
        seats = work.pq & enrolled
        status = "pq_only"
    else:
        return Reading("unknown_policy", 0, total)
    weight = sum(value for seat, value in weights.items() if seat in seats)
    if 3 * weight <= 2 * total:
        status = "insufficient"
    return Reading(status, weight, total)


def scenarios():
    first = Checkpoint(1, 1, "first", "r1", 100)
    dual = Checkpoint(2, 2, "first", "r2", 250)
    rotated = Checkpoint(3, 2, "next", "r3", 300)
    retired = Checkpoint(4, 3, "next", "r4", 400)
    resumed = Checkpoint(5, 3, "next", "r5", 500)
    empty = frozenset()
    old = frozenset("ABCD")
    new = frozenset("ABCE")
    queued = Evidence(dual, old, frozenset("ABC"))
    fresh = Evidence(resumed, empty, frozenset("ABE"))
    return {
        "voluntary": read(1, 100, first, Evidence(first, old, empty)),
        "overlap": read(2, 250, dual, queued),
        "rotation": read(3, 300, rotated, Evidence(rotated, new, new)),
        "outage": read(4, 400, None, queued),
        "restart": read(4, 401, retired, queued),
        "retirement": read(4, 401, retired, Evidence(retired, new, new)),
        "legacy_retry": read(5, 500, resumed, replace(fresh, classical=new, pq=empty)),
        "resumed": read(5, 500, resumed, fresh),
        "late_delivery": read(5, 681, resumed, fresh),
    }


if __name__ == "__main__":
    print(json.dumps({name: asdict(result) for name, result in scenarios().items()}, indent=2))
