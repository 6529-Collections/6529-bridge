"""Construct a warm V35 link from a sealed synthetic prefix and an existing frontier."""

from finality.codec import hx
from reader.codec import check, u
from research.r20_compact.replay import keys
from research.r20_compact.source import point
from research.r20_early_input.prefix import _Available
from research.r20_early_input.source import _replay, opened
from research.r20_early_input.votes import Finality, weight
from research.r20_indexed.path import opening
from research.r20_large_input import source as native
from research.r20_list import parse_list
from research.r20_native.replay import describe, start_pin
from research.r20_reuse.outbound import state_of
from tools.r19.compact import justified

ANCHOR = 5448
START = 5472
END = 6064
PER_DAY = 288
FIX = 264


def _window(old, slot, through):
    check(
        all(type(i) is int for i in (old, slot, through))
        and ANCHOR <= old < slot <= END
        and old % 8 == slot % 8 == 0,
        "outside aligned routine range",
    )
    check(slot + 17 <= through <= slot + 23, "unsupported support window")
    # Aligned checkpoints can never be less than 24 slots apart when the
    # earlier support ends at old+22. No old+23 frame is needed.
    check(slot > old + 22, "overlaps previous support")
    for candidate in (old, slot):
        day_slot = candidate % PER_DAY
        check(day_slot <= FIX, "support crosses day")
        check(day_slot <= FIX - 24 or day_slot == FIX, "proof straddles fix")
    fixing = slot // PER_DAY * PER_DAY - 24
    check(old >= fixing, "missing prior handover")
    return fixing


def _roster(a, day):
    rows = a.rows.get(day)
    seats = len(a.rows[native.FIRST])
    native.width(seats)
    check(rows is not None and len(rows) == seats, "missing roster installation")
    raw = u(seats, 4) + b"".join(
        kid + key + account + u(w) + bytes((first, active))
        for account, active, first, kid, key, _, w in rows
    )
    roster = parse_list(day, raw)
    check(roster.w == roster.x > 0 and roster.f == 0, "unsupported activity")
    return roster


def _prior(a, old, slot, fixing):
    """Compare with the exact old decision and the rows required on destination."""
    seats = len(a.rows[native.FIRST])
    check(
        start_pin(a.initial) == a.pin == bytes.fromhex(native.pins(seats)["bootstrap"]),
        "wrong bootstrap",
    )
    day = native.FIRST + slot // PER_DAY
    roster = _roster(a, day)
    selected = a.frames[slot - 1][1]
    fix = a.frames[fixing - 1]
    check(
        selected[0] == a.initial[-1][0]
        and selected[1] == 20
        and selected[16] == a.initial[4][19]
        and selected[11] == roster.root
        and fix[1][12:14] == (roster.root, fixing + 24)
        and a.final.get(fixing // 8) == (fixing + 16, hx(describe(fix)[1])),
        "wrong scheduled roster or old decision",
    )
    if fixing in native.FIXES:
        native.wide.audit_plan(fix, a.paths, fixing, day, roster)

    previous_day = native.FIRST + old // PER_DAY
    installed = _roster(a, previous_day) if old == fixing else roster
    earlier = a.frames[old - 1]
    e = old // 8
    root = describe(earlier)[1]
    check(
        earlier[1][11] == installed.root and a.final.get(e) == (old + 16, hx(root)),
        "wrong previous frontier",
    )
    # Only this trial's previously screened +6 support shape is admitted.
    end = old + 22
    parent = state_of(a.frames[end - 1])
    ffg = Finality.read(opened(a, end, parent, 0x0C1A))
    mask = native.mask(opened(a, end, parent, 0x0C19, e + 2), seats)
    check(
        ffg.finalized == (e, root)
        and mask.bit_count() == 6 * native.width(seats)
        and weight(mask, a.rows[previous_day]) == ffg.current_weight
        and justified(
            ffg.current_weight, {"w": installed.w, "x": installed.x, "f": installed.f}
        ),
        "unconfirmed previous support",
    )


def routine_link(loaded, old, slot, through, *, index=None):
    """Return (installed-list link, terminal offset from T, credited weight).

    The caller must independently match the old frontier and installed rows
    on destination. A publication may be skipped, a fixing decision may not.
    """
    fixing = _window(old, slot, through)
    check(through <= len(loaded.frames), "requested prefix unavailable")
    _prior(loaded, old, slot, fixing)
    t = slot + 16

    def proof(at, key):
        value = loaded.paths.get(at, {}).get(key)
        check(type(value) is bytes, "missing routine opening")
        return value

    proofs = [proof(t - 1, k) for k in keys(t // 8, True)]
    proofs[7:7] = [proof(t, "0x0c1a"), None]
    link = (
        point(loaded.frames[slot - 1]),
        point(loaded.frames[t - 2]),
        opening(loaded, old, slot, index),
        [],
        [],
        proofs,
        _Available(loaded.frames, t, through),
    )
    short, steps = _replay(link, loaded, slot, old)
    return short, len(steps) - 1, steps[-1]["weight"]
