"""Build installed-list evidence from the frames available at an inclusive slot.

The caller supplies a sealed prefix from the same pinned native reader.
The available suffix may stop before the last slot of the target epoch.
"""

from dataclasses import dataclass

from reader.codec import check
from research.r20_compact.replay import keys
from research.r20_compact.source import point
from research.r20_indexed.path import opening

from .source import PREVIOUS, shorten


@dataclass(frozen=True)
class _Available:
    """Index frames on demand so even an advertised later frame need not be read."""

    frames: list
    first: int
    through: int

    def __len__(self):
        return self.through - self.first + 1

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        if not 0 <= index < len(self):
            raise IndexError(index)
        return self.frames[self.first - 1 + index]


def early_link(loaded, old, slot, through, *, index=None):
    """Return (shortlink, offset from T, credited weight) or refuse the prefix.

    Heights equal slots in this gapless fixture. P = E + 15, T = P + 1.
    Exactly two to eight frames may be available after P. A prefix that
    has not reached the native threshold never falls forward to a later slot.
    """
    check(
        all(type(i) is int for i in (old, slot, through))
        and slot in PREVIOUS
        and old == PREVIOUS[slot],
        "wrong catch-up route",
    )
    t = slot + 16
    check(t + 1 <= through <= t + 7, "unsupported support window")
    check(through <= len(loaded.frames), "requested prefix unavailable")
    selected = point(loaded.frames[slot - 1])
    parent = point(loaded.frames[t - 2])
    check(
        selected[1][2] == slot
        and parent[1][2] == t - 1
        and slot // 288 == through // 288,
        "different checkpoint interval",
    )

    def proof(at, key):
        value = loaded.paths.get(at, {}).get(key)
        check(type(value) is bytes, "missing prefix opening")
        return value

    proofs = [proof(t - 1, k) for k in keys(t // 8, selected[1][1] >= 3)]
    # shorten inserts the terminal Finality opening only once it has checked
    # the earliest passing frame. No independent old terminal is supplied.
    proofs[7:7] = [proof(t, "0x0c1a"), None]
    link = (
        selected,
        parent,
        opening(loaded, old, slot, index),
        [],
        [],
        proofs,
        _Available(loaded.frames, t, through),
    )
    return shorten(link, loaded)
