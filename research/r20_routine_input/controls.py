"""Refusal and equivalence cases on the same validated in-memory archive."""

from dataclasses import replace

from reader.codec import check
from research.r20_early_input.test_prefix import clip
from research.r20_large_input import source as native

from .prefix import ANCHOR, routine_link


def _refused(a, old, slot, through, reason):
    try:
        routine_link(a, old, slot, through)
    except ValueError as exc:
        check(str(exc) == reason, "wrong refusal")
    else:
        raise ValueError("unexpected admission")


def controls(a, result):
    for old, slot in (
        (5448, 5472),
        (5472, 5496),
        (5448, 5568),
        (5736, 5760),
        (6000, 6024),
        (6024, 6064),
    ):
        _refused(
            clip(a, slot + 21), old, slot, slot + 21, "insufficient same-day support"
        )
    for old, slot in ((5712, 5760), (5448, 6024), (5736, 6064)):
        _refused(a, old, slot, slot + 22, "missing prior handover")
    _refused(a, 5472, 5488, 5510, "overlaps previous support")
    _refused(a, 5472, 5496, 5520, "unsupported support window")
    _refused(clip(a, 5517), 5472, 5496, 5518, "requested prefix unavailable")
    _refused(replace(a, pin=bytes(32)), ANCHOR, 5472, 5494, "wrong bootstrap")
    # New active rows cannot be replaced by yesterday's weights.
    for day in (20765, 20766, 20767):
        slot = (day - native.FIRST) * 288
        rows = {**a.rows, day: a.rows[day - 1]}
        _refused(
            replace(a, rows=rows),
            slot - 24,
            slot,
            slot + 22,
            "wrong scheduled roster or old decision",
        )
    final = {**a.final, ANCHOR // 8: (ANCHOR + 16, "0x" + "00" * 32)}
    _refused(
        replace(a, final=final),
        ANCHOR,
        5472,
        5494,
        "wrong scheduled roster or old decision",
    )
    for earlier, later, slot in (
        (5448, 5472, 5496),
        (5448, 5544, 5568),
        (5448, 5712, 5736),
        (5736, 6000, 6024),
    ):
        left = result["pairs"][f"{earlier}-{slot}"]
        right = result["pairs"][f"{later}-{slot}"]
        check(left["digest"] != right["digest"], "reused old ancestry")
        check(dict(left, digest=right["digest"]) == right, "different selected state")
    return {"refused": 17, "equivalent": 4}
