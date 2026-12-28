"""Assemble unsigned direct-call bytes after an operator selects a supported native prefix."""

from dataclasses import dataclass
from pathlib import Path

from reader.codec import check
from research.r20_catchup.build import NAME, previous, verify
from research.r20_early_input.prefix import early_link
from research.r20_early_input.source import ancestry
from research.r20_large import transport
from research.r20_large_input import source
from research.r20_routine_input.prefix import ANCHOR, routine_link
from tools.r19.sepolia import calldata, raw

from .path import endpoint, opening


@dataclass(frozen=True)
class Checkpoint:
    height: int
    root: bytes

    def match(self, loaded):
        check(
            type(self.height) is int
            and 0 <= self.height <= len(loaded.frames)
            and type(self.root) is bytes
            and len(self.root) == 32
            and self.root == endpoint(loaded, self.height),
            "different accepted checkpoint",
        )


@dataclass(frozen=True)
class Request:
    operation: str
    data: bytes
    height: int
    root: bytes
    terminal: int
    credit: int


class V39:
    """Build only for the two pinned local calendars. This API cannot sign or broadcast."""

    def __init__(self, build, seats):
        self.spec = verify(Path(build), seats, 39)
        self.controller = previous.artifact(
            Path(build) / "lab/work/foundry-out", NAME, NAME
        )

    def encode(self, method, *values):
        payload = raw(calldata(self.controller, method, *values))
        check(len(payload) <= 125_000, "outside transaction input budget")
        return payload

    def build(
        self, loaded, *, frontier, published, selected, through, operation, index
    ):
        check(
            loaded.pin.hex() == self.spec["bootstrap"]
            and len(loaded.rows[source.FIRST]) == self.spec["seats"]
            and type(through) is int
            and through == len(loaded.frames)
            and 0 <= published.height <= frontier.height <= selected.height
            and type(selected.height) is int
            and selected.height + 17 <= through <= selected.height + 23,
            "incompatible height or verifier",
        )
        for chk in (frontier, published, selected):
            chk.match(loaded)
        old, slot = frontier.height, selected.height
        if operation == "publishFix":
            check(
                slot == old > published.height and slot % 288 == 264,
                "missing prepared handover",
            )
            extra = opening(loaded, published.height, slot, index)
            ancestry(extra, loaded, published.height, slot)
            data = self.encode(operation, loaded.frames[slot - 1][1], extra)
            # Stored support is an independently checked contract precondition.
            return Request(operation, data, slot, selected.root, 0, 0)
        check(
            old < slot
            and (
                operation == "handover"
                and slot % 288 == 264
                or operation == "advance"
                and frontier == published
                or operation == "catchUp"
                and old > published.height
            ),
            "wrong publication mode",
        )
        builder = early_link if old < ANCHOR else routine_link
        link, offset, credit = builder(loaded, old, slot, through, index=index)
        check(
            len(link[-1]) == offset + 1 and slot + 16 + offset <= through,
            "unsupported prefix",
        )
        weights = transport.roster.weights(loaded.rows[source.FIRST + slot // 288])
        payload = transport.envelope(link, weights, b"", 0, len(link[-1]))
        extra = ()
        if operation == "catchUp":
            path = opening(loaded, published.height, slot, index)
            ancestry(path, loaded, published.height, slot)
            extra = (path,)
        return Request(
            operation,
            self.encode(operation, payload, *extra),
            slot,
            selected.root,
            slot + 16 + offset,
            credit,
        )
