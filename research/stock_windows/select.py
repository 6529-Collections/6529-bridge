"""Select daily delayed links from a sealed prior-authority history. No EVM acceptance here."""

from collections import Counter, defaultdict

from eth_hash.auto import keccak

from reader.codec import check
from reader.votes import Seat, native_roster_root
from tools.r19 import native_audit as audit
from tools.r19 import native_relay as wire
from tools.r19.compact import hx, tag, word
from tools.r19.sepolia import raw

from .origins import Y, origin

ANNUAL_RELEASE = Y.release
FIRST = wire.FIRST_DAY
MS = wire.STOCK_SLOT_MS
DAY, FIX = wire.slots_per_day(MS), wire.FIX_MS // MS
EPOCHS = DAY // 8
ZERO = bytes(32)


class Unsupported(ValueError):
    """Valid native observations can be outside the local verifier's narrow policy."""


def require(valid, reason):
    if not valid:
        raise Unsupported(reason)


def verify_list(roster, day, expected):
    entries = roster["entries"]
    require(1 <= len(entries) <= 32, "unsupported-roster-size")
    check(
        roster["day"] == day and roster["root"] == expected,
        "roster lacks prior authority",
    )
    audit.totals(roster)
    seats = []
    for account, active, first, key, compressed, point, weight in wire.entries(roster):
        check(
            type(active) is bool
            and type(first) is bool
            and len(account) == 32
            and 0 <= weight < 2**64
            and len(compressed) == 48
            and len(point) == 96
            and tag("KeyId", word(4), keccak(compressed)) == key
            and (not seats or seats[-1].key < key),
            "invalid roster entry",
        )
        seats.append(Seat(key, account, compressed, weight, first, active))
    check(
        0 < roster["w"] < 2**64 and hx(native_roster_root(seats, day)) == expected,
        "wrong roster commitment",
    )


def changed(old, new):
    def index(roster):
        return {
            e["keyId"]: (e["account"], e["active"], e["first"], e["weight"])
            for e in roster["entries"]
        }

    a, b = index(old), index(new)
    return {
        "day": new["day"],
        "added": sorted(b.keys() - a.keys()),
        "removed": sorted(a.keys() - b.keys()),
        "updated": sorted(k for k in a.keys() & b.keys() if a[k] != b[k]),
    }


def fields(source, row):
    """Bind the loaded state to the selected clock and schedule, including day 18 onward."""
    s = wire.state(row["state"])
    slot, h = row["slot"], row["height"]
    offset, within = divmod(slot, DAY)
    day = FIRST + offset
    rule = min(offset + 1, 18)
    check(
        0 < h <= slot
        and day == row["day"]
        and row["epoch"] == slot // 8
        and row["rule"] == rule
        and row["timeMs"] == FIRST * wire.DAY_MS + slot * MS,
        "clock or version",
    )
    check(
        s[:5] == (source.start[-1][0], rule, h, row["timeMs"], row["epoch"])
        and hx(s[0]) == row["network"]
        and s[16] == source.start[4][rule - 1]
        and keccak(raw(row["state"])) == raw(row["stateCommitment"]),
        "state or schedule",
    )
    check(hx(s[11]) == source.lists[day]["root"], "wrong old roster")
    check(
        (s[12] != ZERO and s[13] == (offset + 1) * DAY)
        if within >= FIX
        else (s[12] == ZERO and s[13] == 0),
        "wrong handover slot",
    )
    return hx(s[12])


def point(row, prefix):
    return row[prefix + "Epoch"], row[prefix + "Root"]


def initial(source, selected, parent, t):
    """Read the prior/current checkpoints and participation behind P using actual heights."""
    row = parent
    targets = {}
    seen = defaultdict(set)
    while True:
        for epoch in (t - 1, t - 2):
            if row["slot"] <= epoch * 8:
                targets.setdefault(epoch, row)
        for first in row["first"]:
            duty = first["slot"] // 8
            if duty >= t - 2:
                check(
                    t - 2 <= duty < t and first["keyId"] not in seen[duty],
                    "invalid prior participation",
                )
                seen[duty].add(first["keyId"])
        if t - 2 in targets:
            break
        check(row["height"] > selected["height"], "missing retained checkpoint")
        earlier = source.row(row["height"] - 1)
        check(
            earlier["root"] == row["parent"] and earlier["slot"] < row["slot"],
            "broken prior",
        )
        row = earlier
    if selected["epoch"] == t - 2:
        check(targets[t - 2]["root"] == selected["root"], "wrong prior checkpoint")
    roster = source.lists[parent["day"]]
    weights = {e["keyId"]: e["weight"] if e["active"] else 0 for e in roster["entries"]}
    for i, key in ((2, "prevTargetWeight"), (1, "currTargetWeight")):
        keys = seen[t - i]
        check(
            keys <= weights.keys() and parent[key] <= sum(weights[k] for k in keys),
            "impossible prior tally",
        )
    state = audit.Finality(
        point(parent, "prevJustified"),
        point(parent, "justified"),
        point(parent, "finalized"),
        parent["bits"],
        parent["prevTargetWeight"],
        parent["currTargetWeight"],
    )
    return state, targets, seen


def support(source, selected, parent, t, successor, candidate):
    day = selected["day"]
    roster = source.lists[day]
    minimum = audit.minimum(roster)
    state, targets, seen = initial(source, selected, parent, t)
    before = parent
    steps, boundaries = [], []
    candidate.update(steps=steps, boundaries=boundaries, minimum=minimum)
    for size in range(1, 18):
        h = parent["height"] + size
        require(h <= source.limit, "end-of-prefix")
        row = source.row(h)
        epoch = row["epoch"]
        require(row["day"] == day, "cross-day-support")
        announced = fields(source, row)
        check(
            row["parent"] == before["root"]
            and row["slot"] > before["slot"]
            and (successor == hx(ZERO) or announced == successor),
            "broken suffix or different announcement",
        )
        endorsed = False
        if epoch != before["epoch"]:
            require(epoch == before["epoch"] + 1, "missing-support-epoch")
            check(t <= epoch <= t + 2, "unexpected boundary")
            boundaries.append(h)
            targets[epoch] = row if row["slot"] % 8 == 0 else before
            if epoch > t:
                # Transition consumes the tally before admitting any vote in this block.
                step = epoch - t
                weight = state.curr_weight if step == 1 else state.prev_weight
                steps.append(
                    {"epoch": epoch, "height": h, "slot": row["slot"], "weight": weight}
                )
                check(0 <= weight <= roster["x"], "impossible target weight")
                endorsed = weight >= minimum
                keys_before = seen[t].copy()
            state.step(epoch - 1, source.lists, targets, slot_ms=MS)
            if endorsed:
                check(state.bits & step, "missing justification bit")
        for vote in row["votes"]:
            require(
                vote["slot"] // 8 in (epoch, epoch - 1)
                and vote["slot"] < row["slot"]
                and vote["day"] == day,
                "unsupported-vote-window",
            )
        audit.include(row, state, source.lists, targets, seen, Counter(), slot_ms=MS)
        state.check_row(row)
        if size == 1:
            check(
                epoch == t and state.finalized == (selected["epoch"], selected["root"]),
                "different realization",
            )
        if endorsed:
            check(2 <= size <= 17 and len(boundaries) in (2, 3), "wrong suffix shape")
            candidate.update(
                support=h,
                supportEpoch=epoch,
                supportSlot=row["slot"],
                supportRoot=row["root"],
                weight=weight,
                frames=size,
                immediatelySuperseded=state.current[0] != t,
                participants=sum(
                    1 << i
                    for i, e in enumerate(roster["entries"])
                    if e["keyId"] in keys_before
                ),
            )
            return
        if epoch == t + 2:
            raise Unsupported("insufficient-target-weight")
        before = row
    raise Unsupported("unsupported-suffix")


def assess(source, record, day):
    """Evaluate one native observation. Unsupported shapes are explicit, inconsistent rows fail closed."""
    e, h, target = record["epoch"], record["height"], record["seenAtHeight"]
    t, rem = divmod(record["seenAtSlot"], 8)
    item = {
        "day": day,
        "epoch": e,
        "slot": record["slot"],
        "height": h,
        "root": record["root"],
        "parent": target - 1,
        "targetEpoch": t,
        "target": target,
        "targetSlot": record["seenAtSlot"],
    }
    try:
        require(record["slot"] == 8 * e, "skipped-selected-start")
        require(e + 2 <= t <= e + 4, "outside-realization-range")
        require(not rem, "skipped-target-start")
        require(t // EPOCHS == day - FIRST, "cross-day-target")
        require(target <= source.limit, "end-of-prefix")
        selected, parent, realized = [source.row(k) for k in (h, target - 1, target)]
        check(
            selected["root"] == record["root"]
            and selected["slot"] == record["slot"]
            and selected["epoch"] == e
            and selected["day"] == day,
            "wrong selected record",
        )
        check(
            realized["slot"] == t * 8
            and point(realized, "finalized") == (e, selected["root"])
            and parent["finalizedEpoch"] < e,
            "different recorded realization",
        )
        require(
            parent["epoch"] == t - 1 and parent["day"] == day, "missing-parent-epoch"
        )
        check(
            0 < parent["height"] - h <= parent["slot"] - selected["slot"],
            "wrong parent distance",
        )
        successor = fields(source, selected)
        announced = fields(source, parent)
        check(successor == hx(ZERO) or announced == successor, "different next roster")
        item.update(
            next=successor,
            roster=source.lists[day]["root"],
            rule=selected["rule"],
            targetRoot=realized["root"],
            parentRoot=parent["root"],
            parentSlot=parent["slot"],
        )
        support(source, selected, parent, t, successor, item)
        item["result"] = "eligible"
    except Unsupported as exc:
        item["result"] = str(exc)
    return item


def plan(source, days):
    """One route starting at the trusted genesis. Stop before the first unconnected day."""
    check(
        type(days) is int and 0 <= days <= 366 and source.slot_ms == MS,
        "wrong route or clock",
    )
    expected_release = (
        origin(getattr(source, "stock_profile", "y")).release
        if source.day_limit == 366
        else wire.STOCK_RELEASE
    )
    check(
        source.start[3] == expected_release and len(source.start[4]) == 18,
        "wrong stock schedule",
    )
    out = {"handover": [], "refusals": [], "changes": [], "stop": None}
    expected = hx(source.start[-1][11])
    prior = None
    for index in range(days):
        day = FIRST + index
        try:
            require(index < source.day_limit, "outside-calendar")
            require(day in source.lists, "missing-roster")
            roster = source.lists[day]
            verify_list(roster, day, expected)
            if prior:
                change = changed(prior, roster)
                if any(change[key] for key in ("added", "removed", "updated")):
                    out["changes"].append(change)
            saw = False
            for epoch in range(index * EPOCHS + FIX // 8, (index + 1) * EPOCHS):
                if epoch not in source.records:
                    continue
                saw = True
                record = source.records[epoch]
                check(record["epoch"] == epoch, "epoch index")
                item = assess(source, record, day)
                if item["result"] != "eligible":
                    out["refusals"].append(item)
                    continue
                expected = item["next"]
                if day + 1 in source.lists:
                    check(
                        source.lists[day + 1]["root"] == expected,
                        "conflicting announced successor",
                    )
                out["handover"].append(item)
                prior = roster
                break
            else:
                raise Unsupported(
                    "no-supported-window" if saw else "missing-finalized-record"
                )
        except Unsupported as exc:
            out["stop"] = {"day": day, "reason": str(exc)}
            break
    return out


def terminal(source, route, *, epoch=None, height=None):
    """Select a same-day publication after the prepared path without authorizing another roster.

    Recompute from the authenticated source. A supplied plan or requested root
    cannot confer authority on a day that the reader could not reach.
    """
    n = len(route["handover"])
    check(route["stop"] is None and route == plan(source, n), "unconnected route")
    check(n < source.terminal_limit, "outside calendar")
    for value in (epoch, height):
        check(
            value is None or (type(value) is int and value > 0),
            "invalid terminal coordinate",
        )
    day = FIRST + n
    check(day in source.lists, "missing terminal roster")
    expected = route["handover"][-1]["next"] if n else hx(source.start[-1][11])
    verify_list(source.lists[day], day, expected)
    refusals = []
    for e in range(n * EPOCHS, n * EPOCHS + FIX // 8):
        if e < 2 or (epoch is not None and epoch != e):
            continue
        rec = source.records.get(e)
        if rec is None or (height is not None and rec["height"] != height):
            continue
        check(rec["epoch"] == e, "epoch index")
        item = assess(source, rec, day)
        if item["result"] == "outside-export-window":
            raise Unsupported("terminal requires unavailable detailed rows")
        if item["result"] != "eligible":
            refusals.append(item)
            continue
        check(
            item["next"] == hx(ZERO) and item["slot"] >= n * DAY,
            "unexpected terminal authority",
        )
        item.update(
            elapsedMs=item["slot"] * MS,
            afterDayStartMs=(item["slot"] - n * DAY) * MS,
            refusals=refusals,
        )
        if n:
            item["rosterChange"] = changed(source.lists[day - 1], source.lists[day])
        return item
    raise Unsupported(
        "no terminal match: "
        + (refusals[0]["result"] if refusals else "missing-finalized-record")
    )
