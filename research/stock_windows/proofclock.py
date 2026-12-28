"""Closed proofclock reference. This loader does not open an active writer."""

from types import SimpleNamespace

from research.delay_windows import archive
from tools.r19 import native_relay as wire


def proofclock(prefix):
    history = archive.load(prefix)
    profile = archive.read(prefix / "evidence/profile.json")
    start = wire.start(profile, slot_ms=wire.STOCK_SLOT_MS)
    return SimpleNamespace(
        start=start,
        slot_ms=wire.STOCK_SLOT_MS,
        day_limit=18,
        terminal_limit=18,
        limit=len(history.rows),
        records=history.records,
        lists=history.rosters,
        row=history.rows.__getitem__,
    )
