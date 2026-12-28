"""Staged ABI for the sealed multi-cohort trials and the Trial 05 control."""

from research.thousand_input import FRAME, LINK, META, PRIOR, batches, readback
from research.thousand_input.wire import payloads as staged

from .source import package


def payloads(data, size=32):
    """Yield method, height and checked ABI bytes. Size is signatures per page."""
    return staged(data, size, seats=data["seats"])


__all__ = [
    "FRAME",
    "LINK",
    "META",
    "PRIOR",
    "batches",
    "package",
    "payloads",
    "readback",
]
