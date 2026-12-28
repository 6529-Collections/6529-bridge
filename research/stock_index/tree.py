"""Immutable complete subtrees. A short right suffix is folded at query time."""

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.compact import word

NODE = keccak(b"6529.MerkleNode.v1")
HISTORY = keccak(b"6529.TxHistory.v2")


def pair(a, b):
    return keccak(NODE + a + b)


class Tree:
    def __init__(self, leaves):
        check(len(leaves) > 0 and len(leaves) % 32 == 0, "incomplete leaf list")
        levels = [bytes(leaves)]
        while len(levels[-1]) >= 64:
            row = levels[-1]
            nxt = bytearray()
            for i in range(0, len(row) - 63, 64):
                nxt.extend(keccak(NODE + row[i : i + 64]))
            levels.append(bytes(nxt))
        self.levels = tuple(levels)
        self.count = len(levels[0]) // 32

    @classmethod
    def restore(cls, levels):
        tree = cls.__new__(cls)
        tree.levels = tuple(levels)
        tree.count = len(levels[0]) // 32
        return tree

    def node(self, offset, width):
        # All ranges are aligned. Incomplete ranges only occur on the right.
        power = width.bit_length() - 1
        n = 1 << power
        pos = (offset >> power) * 32
        left = self.levels[power][pos : pos + 32]
        return left if n == width else pair(left, self.node(offset + n, width - n))

    def root(self, end):
        check(type(end) is int and 1 <= end <= self.count, "invalid history end")
        return keccak(HISTORY + word(end) + self.node(0, end))

    def siblings(self, start, end):
        check(
            type(start) is int and type(end) is int and 0 <= start < end <= self.count,
            "invalid history range",
        )
        # Opening the successor at height start+1 means leaf index start.
        offset, width = 0, end
        seq = []
        while width > 1:
            left = 1 << ((width - 1).bit_length() - 1)
            if start < offset + left:
                seq.append(self.node(offset + left, width - left))
                width = left
            else:
                seq.append(self.node(offset, left))
                offset += left
                width -= left
        seq.reverse()
        return seq
