"""Offline shape checks. The placeholders below provide no signature or authorization."""

from unittest import TestCase

from finality.codec import h
from reader.codec import u

from .build import groups
from .pages import pages, tree
from .source import vote_shape


def combine(a, b):
    return h("MerkleSumNode.v1", *a, *b), a[1] + b[1]


def placeholders(size):
    return [(u(i, 32), True, False, u(i, 32), bytes(48), bytes(96), i + 1) for i in range(size)]


class Many(TestCase):
    def test_cuts(self):
        for n, widths in ((2000, (125, 125)), (4096, (170, 171, 171))):
            self.assertEqual(groups(n), widths)
            k = len(widths)
            for j in range(8):
                cuts = [n * (j * k + c) // (8 * k) for c in range(k + 1)]
                self.assertEqual(tuple(b - a for a, b in zip(cuts, cuts[1:])), widths)
                self.assertEqual((cuts[0], cuts[-1]), (j * n // 8, (j + 1) * n // 8))
        for n in (1000, 2048, 4095):
            with self.assertRaisesRegex(ValueError, "unsupported electorate"):
                groups(n)

    def test_native_counts(self):
        for n, mask in ((2000, 3), (4096, 7)):
            width = n // 8
            header = u(3, 2) + u(1, 4) + u(254 + 2 * width, 4) + u(286) + bytes(144)
            counts = u(mask, 2) + u(width, 4) + u(1, 2) * width
            def check_item(field, items=1):
                vote_shape((header + field + bytes(96), None, None, None, [None] * items), 286, n)

            check_item(counts)
            for bad in (u(1, 2) + counts[2:], counts[:-2], counts[:-2] + bytes(2), counts[:-2] + u(2, 2)):
                with self.assertRaisesRegex(ValueError, "grouped committee"):
                    check_item(bad)
            with self.assertRaisesRegex(ValueError, "grouped committee"):
                check_item(counts, 2)

    def test_paths(self):
        for n, depth, last in ((2000, 4, 80), (4096, 5, 128)):
            rows = placeholders(n)
            root, (w, x, f), _, _ = tree(rows, 20747)
            self.assertEqual((w, x, f), (n * (n + 1) // 2,) * 2 + (0,))
            parts = list(pages(rows, 20747, root))
            self.assertEqual([len(p) // 218 for _, p, _ in parts], [128] * (2**depth - 1) + [last])
            for offset, data, proof in parts:
                self.assertEqual(proof[:16], u(x) + u(f))
                self.assertEqual(len(proof), 16 + 40 * depth)
                nodes = []
                for pos in range(0, len(data), 218):
                    row = data[pos:pos + 218]
                    weight = int.from_bytes(row[112:120], "big")
                    nodes.append((h("ChainRosterLeaf.v1", row[:32], row[80:112], weight, 0, 1), weight))
                while len(nodes) > 1:
                    nodes = [nodes[i] if i + 1 == len(nodes) else combine(nodes[i], nodes[i+1])
                             for i in range(0, len(nodes), 2)]
                value = nodes[0]
                for i in range(depth):
                    p = 16 + i * 40
                    sibling = (proof[p:p+32], int.from_bytes(proof[p+32:p+40], "big"))
                    value = combine(sibling, value) if offset >> (7 + i) & 1 else combine(value, sibling)
                self.assertEqual(h("ChainRosterRoot.v1", 20747, n, *value, x, f), root)
            with self.assertRaisesRegex(ValueError, "unrelated public roster"):
                list(pages(rows, 20746, root))
            rows[127], rows[128] = rows[128], rows[127]
            with self.assertRaisesRegex(ValueError, "invalid flags or key order"):
                tree(rows, 20747)
