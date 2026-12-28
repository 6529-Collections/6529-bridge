"""Reconcile each warm checkpoint with the separate clipped native report."""

from itertools import pairwise
from time import perf_counter_ns

from finality.codec import hx
from reader.codec import check
from research.r20.day_one import report, totals
from research.r20.model import ZERO
from research.r20_catchup.progress import FIRST, Book
from research.r20_catchup.run import accepted
from research.r20_early_input.report import claim
from research.r20_early_input.test_prefix import clip
from research.r20_routine_input.prefix import ANCHOR, END, routine_link
from research.r20_routine_input.report import FIXES, schedules
from tools.r19.shs_cost import raw


class Routine(Book):
    """Advance only from the last confirmed native frontier."""

    def __init__(self, lab, loaded, stops, oracle, version):
        super().__init__(lab, loaded, stops, version)
        self.observations = {}
        self.oracle = oracle
        self.times = []

    def build_link(self, slot):
        if self.old < ANCHOR:
            return super().build_link(slot)
        start = perf_counter_ns()
        through = slot + 22
        view = clip(self.loaded, through)
        link, offset, votes = routine_link(view, self.old, slot, through)
        self.times.append((perf_counter_ns() - start) // 1000)
        expected = self.oracle["pairs"][f"{self.old}-{slot}"]
        total = sum(row[-1] for row in view.rows[FIRST + slot // 288])
        check(
            offset == 6 and claim(link, 35, votes, total) == expected,
            "different native prediction",
        )
        self.observations[slot] = claim(link, self.version, votes, total)["observed"]
        return link, offset, votes

    def check_point(self, pair, publish):
        row = self.confirmed[-1]
        expected = self.oracle["pairs"][pair]
        root = raw(expected["root"])
        observed = raw(self.observations[expected["slot"]])
        check(
            f"{row['from']}-{row['slot']}" == pair
            and row["root"] == expected["root"]
            and row["target"] == expected["t"]
            and row["support"] == expected["last"]
            and row["tally"] == expected["tally"]
            and hx(self.cursor[9]) == expected["roster"]
            and self.read("frontierReceipt", root) == observed
            and self.read("observation", root) == (observed if publish else ZERO),
            "destination disagrees with native evidence",
        )


def seed(b):
    """Start each schedule on a fresh chain including all earlier handovers."""
    b.install(FIRST, 1)
    rows = b.lab.receipts
    initial = len(rows)
    for i, slot in enumerate(range(264, ANCHOR + 1, 288)):
        b.finish(slot, 1 + i % 2, "handover")
        if slot == ANCHOR:
            b.release_fix(2)
        b.open_next(slot, True, 2 - i % 2)
    anchor = b.oracle["anchor"]
    check(
        len(b.confirmed) == 19
        and len(b.publications) == 1
        and b.old == b.public[5] == anchor["slot"] == ANCHOR
        and hx(b.public[1]) == anchor["root"]
        and b.public == b.cursor
        and b.old + b.spans[ANCHOR] == anchor["through"],
        "incorrect warm starting point",
    )
    return initial, len(rows)


def phase(b, slot, previous, how, seat):
    rows = b.lab.receipts
    start = len(rows)
    b.finish(slot, seat, how)
    after = len(rows)
    b.check_point(f"{previous}-{slot}", how != "handover")
    if slot in FIXES:
        b.open_next(slot, True, 3 - seat)
    good = [r for r in rows[start:after] if r["accepted"]]
    check(
        len(good) == len(b.stops)
        and good[-1]["seat"] == seat
        and all(r["seat"] != s["seat"] for r, s in pairwise(good)),
        "wrong split or sender",
    )
    return {
        "slot": slot,
        "previous": previous,
        "published": b.public[5],
        "through": slot + b.spans[slot],
        "mode": how,
        "start": start,
        "after": after,
        "end": len(rows),
        "link": accepted(rows[start:after]),
        "other": accepted(rows[after:]),
    }


def exercise(lab, loaded, stops, label, oracle, version=35):
    b = Routine(lab, loaded, stops, oracle, version)
    rows = lab.receipts
    initial, begin = seed(b)
    print(label, "seeded", accepted(rows), flush=True)
    phases = []
    for i, slot in enumerate(schedules()[label]):
        if label == "idle" and slot in FIXES:
            how = "handover"
        elif b.public[5] == b.old:
            how = "advance"
        else:
            how = "catchUp"
        phases.append(phase(b, slot, b.old, how, 1 + i % 2))
    check(
        b.public == b.cursor
        and b.public[5] == END
        and [f"{p['previous']}-{p['slot']}" for p in phases]
        == oracle["routes"][label]["pairs"]
        and [r["to"] for r in b.publications]
        == [ANCHOR] + [p["slot"] for p in phases if p["mode"] != "handover"],
        "wrong schedule",
    )
    result = report(lab)
    good = [r for r in rows if r["accepted"]]
    costs = {
        "initial": accepted(rows[:initial]),
        "history": accepted(rows[initial:begin]),
        "routine": accepted(rows[begin:]),
        "success": totals(good),
        "peakGas": max(r["gas"] for r in good),
        "peakBytes": max(r["size"] for r in good),
        "refusals": totals([r for r in rows if not r["accepted"]]),
    }
    check(
        costs["peakGas"] <= 16_000_000 and costs["peakBytes"] <= 125_000,
        "transaction budget",
    )
    times = {
        "prefixMicros": b.times,
        "simulationMs": [r.pop("simulationMs") for r in rows],
        "inclusionMs": [r.pop("inclusionMs") for r in rows],
    }
    result.update(
        version=version,
        stops=stops,
        profile=label,
        frontiers=b.confirmed,
        publications=b.publications,
        phases=phases,
        costs=costs,
        prediction=oracle["routes"][label],
    )
    if version != 35:
        result["observations"] = b.observations
    return result, times
