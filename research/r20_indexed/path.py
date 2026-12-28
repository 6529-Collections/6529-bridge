"""Bind cached paths to the independently observed A and E before use."""

from reader.codec import check
from research.r20_compact.source import history
from research.r20_native.replay import describe
from tools.r19.shs_cost import hx


def endpoint(loaded, height):
    if height == 0:
        return loaded.initial[2]
    slot, block, _, _ = describe(loaded.frames[height - 1])
    check(
        height == slot
        and height % 8 == 0
        and loaded.final.get(height // 8) == (height + 16, hx(block)),
        "checkpoint missing from observed native finality",
    )
    return block


def opening(loaded, old, end, index=None):
    if index is None:
        return history(loaded.frames, old, end)
    from research.r20_history_index import HistoryIndex

    check(
        type(index) is HistoryIndex
        and type(old) is int
        and type(end) is int
        and 0 <= old < end <= index.count <= len(loaded.frames),
        "wrong indexed prefix",
    )
    return index.history(
        old,
        end,
        old_root=endpoint(loaded, old),
        end_root=endpoint(loaded, end),
        accumulator=loaded.frames[end - 1][1][15],
    )
