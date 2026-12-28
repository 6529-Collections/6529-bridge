"""Strictly pinned six-seat Rule 1 reference. No v2 authorization is inferred."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from reader.codec import blob, check, parse
from research.r20.day_one_check import OLD_KEY, PLAN_KEY, audit, entries
from research.r20_list import Transition
from research.r20_native.day1 import load

from .codec import DAY1_V1, compare

CLOSED = "32dd411d27b35b8e1f539277ee7063a6d4ff53b83cf27282efb8f69bab860d02"
OPENING = "e551fdd2db7f153751db16786547c567669b44e327acccaca162669fcafb2599"


@dataclass(frozen=True, kw_only=True)
class DayOne(Transition):
    archived: bytes

    @property
    def value(self):
        # Keep the signed older trial specific to this fixture. The original
        # Rule 20 encoder must continue to reject a Rule 1 input.
        return self.archived


def day1(directory):
    """Match the original signed v1 handover in its pinned 414-file archive."""
    directory = Path(directory)
    check(
        sha256((directory / "CLOSED.json").read_bytes()).hexdigest() == CLOSED,
        "different sealed set",
    )
    loaded = load(directory)
    _, current = audit(directory, loaded)
    _, _, initial, lists, _, _ = loaded
    raw = (directory / "history/open-264.json").read_bytes()
    check(sha256(raw).hexdigest() == OPENING, "different state openings")
    opened = parse(raw)
    original = blob(opened[PLAN_KEY]["value"], 211)
    check(sha256(original).hexdigest() == DAY1_V1, "different signed value")
    old = entries(20746, lists[20746], blob(opened[OLD_KEY]["value"], 101))
    transition = DayOne(
        initial[-1][0], old, current, 288, initial[4][0], 1, 1, archived=original
    )
    check(compare(transition).v1 == original, "different day-one reconstruction")
    return transition
