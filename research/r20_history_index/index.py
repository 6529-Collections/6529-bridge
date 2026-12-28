"""Compact prefix index. Authentication of the endpoint records belongs to the caller."""

from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import h, root
from reader.codec import check, num, u
from research.r20_compact.source import tx_item
from research.r20_native.action import _sections
from research.r20_native.replay import describe, start_pin
from tools.r19.native_relay import DAY_MS

EMPTY = root("BodySection.v1", [])
WIDTH = 128 + 32 + 4
MAGIC = b"TxH2\x01"


def _hash(value):
    return type(value) is bytes and len(value) == 32 and value != bytes(32)


def _leaf(height, record):
    return h(
        "TxHistoryLeaf.v2",
        height,
        num(record[8:16]),
        keccak(record[:128]),
        record[128:160],
        num(record[160:]),
    )


def _join(left, right):
    return h("MerkleNode.v1", left, right)


class HistoryIndex:
    """Keep only the canonical leaf inputs and complete subtrees. One writer, no filesystem authority."""

    def __init__(self, clock, initial, pin):
        check(_hash(pin) and start_pin(initial) == pin, "wrong pinned bootstrap")
        anchor = initial[-1]
        check(
            _hash(initial[2])
            and anchor[2] == 0
            and anchor[3] == clock.first_day * DAY_MS
            and anchor[4] == 0
            and anchor[15] == h("TxHistory.v2", 0, bytes(32))
            and clock.changes[-1][0] == len(initial[4]),
            "wrong initial state",
        )
        self._clock = clock
        self._network = anchor[0]
        self._schedule = tuple(initial[4])
        self._prefix = (
            MAGIC
            + pin
            + u(clock.slot_ms)
            + u(clock.days, 4)
            + u(len(clock.changes), 4)
            + b"".join(u(v, 4) + u(start) for v, start in clock.changes)
        )
        self._tip = initial[2]
        self._rows = bytearray()
        self._levels = []
        self._slot = 0

    @property
    def count(self):
        return len(self._rows) // WIDTH

    def _root(self, height):
        # A nonterminal block root is exactly the parent in its successor context.
        offset = height * WIDTH + 32
        return (
            self._tip
            if height == self.count
            else bytes(self._rows[offset : offset + 32])
        )

    def _item(self, index):
        return bytes(self._rows[index * WIDTH : (index + 1) * WIDTH])

    def _check_item(self, record, parent):
        c = self._clock
        slot = num(record[:8])
        rule = next(v for v, start in reversed(c.changes) if slot >= start)
        check(
            len(record) == WIDTH
            and self._slot < slot < c.days * c.slots
            and num(record[8:16]) == c.first_day * DAY_MS + slot * c.slot_ms
            and num(record[16:24]) == slot // 8
            and num(record[24:28]) == c.first_day + slot // c.slots
            and num(record[28:32]) == rule
            and record[32:64] == parent
            and _hash(parent)
            and (num(record[160:]) != 0 or record[128:160] == EMPTY),
            "bad block context or empty section",
        )
        return slot

    def _insert(self, record, slot, expected=None):
        # Compute the binary carry before mutating the index. An invalid frame leaves the prefix intact.
        n = self.count
        node = _leaf(n + 1, record)
        complete = [node]
        while n & 1:
            node = _join(bytes(self._levels[len(complete) - 1][-32:]), node)
            complete.append(node)
            n >>= 1
        if expected is not None:
            # Read the older complete peaks right to left. Promote odd nodes unchanged.
            for k in range(len(complete), len(self._levels)):
                if self.count & (1 << k):
                    node = _join(bytes(self._levels[k][-32:]), node)
            check(
                h("TxHistory.v2", self.count + 1, node) == expected,
                "frame history mismatch",
            )
        self._rows.extend(record)
        for k, node in enumerate(complete):
            if k == len(self._levels):
                self._levels.append(bytearray())
            self._levels[k].extend(node)
        self._slot = slot

    def append(self, frame):
        """Append one output of the original sealed reader. Never substitutes for native verification."""
        data, state = frame[:2]
        txs = frame[-1]
        slot, block, _, parent = describe(frame)
        check(
            parent == self._tip
            and state[0] == self._network
            and state[2] == self.count + 1
            and state[4] == slot // 8
            and _hash(block)
            and _hash(state[15]),
            "discontinuous native frame",
        )
        header = data[4:124]
        context, tx_root, count = tx_item(frame)
        check(
            len(context) == 128
            and header[4:36] == self._network
            and num(header[36:40]) == state[1]
            and num(header[48:56]) == state[2]
            and num(context[:8]) == slot
            and num(context[8:16]) == state[3]
            and num(context[28:32]) == state[1]
            and context[32:96] == header[56:120],
            "header or context mismatch",
        )
        record = context + tx_root + u(count, 4)
        self._check_item(record, parent)
        check(state[-1] == self._schedule[state[1] - 1], "wrong activated schedule")
        # The checked reader has authenticated the TX ids. Require exact section count and signature CE.
        _, messages = _sections(data)
        check(
            len(messages) == count
            and all(
                _hash(txid) and sig and message.endswith(sig)
                for message, (txid, sig) in zip(messages, txs, strict=True)
            ),
            "different TX section",
        )
        self._insert(record, slot, state[15])
        self._tip = block

    def extend(self, frames):
        """Consume a new suffix once. On failure, only the successful prefix is retained."""
        for frame in frames:
            self.append(frame)

    def _tree(self, start, k, end):
        # Only one sibling subtree in a proof can contain an incomplete right edge.
        if start + (1 << k) <= end:
            pos = (start >> k) * 32
            return bytes(self._levels[k][pos : pos + 32])
        mid = start + (1 << (k - 1))
        left = self._tree(start, k - 1, end)
        return left if mid >= end else _join(left, self._tree(mid, k - 1, end))

    def history(self, old, end, *, old_root, end_root, accumulator):
        """Open height old+1 against an independently authenticated E, also checking A's parent binding."""
        check(
            type(old) is int and type(end) is int and 0 <= old < end <= self.count,
            "history endpoints",
        )
        check(
            all(_hash(b) for b in (old_root, end_root, accumulator))
            and self._root(old) == old_root
            and self._root(end) == end_root,
            "different authenticated endpoints",
        )
        record = self._item(old)
        node = _leaf(old + 1, record)
        siblings = []
        for k in range((end - 1).bit_length()):
            side = (old >> k) ^ 1
            start = side << k
            if start < end:
                sibling = self._tree(start, k, end)
                siblings.append(sibling)
                node = _join(node, sibling) if side & 1 else _join(sibling, node)
        check(h("TxHistory.v2", end, node) == accumulator, "different end accumulator")
        return b"\x01\x01" + record + u(len(siblings), 1) + b"".join(siblings)

    def save(self, path):
        """Write immutable restart data to a fresh file. No cached Merkle node is trusted on load."""
        check(self.count > 0, "empty index")
        with Path(path).open("xb") as output:
            output.write(self._prefix + u(self.count) + self._tip)
            output.write(self._rows)

    @classmethod
    def load(cls, path, clock, initial, pin, *, count, end_root, accumulator):
        """Restore only when the caller knows the checkpoint and its complete history commitment."""
        result = cls(clock, initial, pin)
        check(
            type(count) is int
            and 0 < count < clock.days * clock.slots
            and _hash(end_root)
            and _hash(accumulator),
            "wrong restart checkpoint",
        )
        prefix = result._prefix + u(count) + end_root
        with Path(path).open("rb") as source:
            check(source.read(len(prefix)) == prefix, "wrong saved history header")
            for i in range(count):
                record = source.read(WIDTH)
                # A restored context's parent is itself included in the externally checked history root.
                parent = initial[2] if not i else record[32:64]
                slot = result._check_item(record, parent)
                result._insert(record, slot, accumulator if i + 1 == count else None)
            check(not source.read(1), "trailing saved history")
        result._tip = end_root
        return result
