"""Page shape and authority tests with public sample data. No external archive or RPC."""

from unittest import TestCase

from finality.codec import h

from .pages import pages, tree
from .unit import sample


class OrderedPages(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.start, cls.rows, _ = sample()

    def test_nonuniform_weights_and_odd_tail(self):
        rows = [(*r[:-1], i + 1) for i, r in enumerate(self.rows)]
        root, (w, x, f), _, _ = tree(rows, 20747)
        self.assertEqual((w, x, f), (500500, 500500, 0))
        parts = list(pages(rows, 20747, root))
        self.assertEqual([len(p) // 218 for _, p, _ in parts], [128] * 7 + [104])
        for offset, data, proof in parts:
            self.assertEqual(proof[:16], x.to_bytes(8, "big") + bytes(8))
            nodes = []
            for pos in range(0, len(data), 218):
                row = data[pos:pos + 218]
                weight = int.from_bytes(row[112:120], "big")
                nodes.append((h("ChainRosterLeaf.v1", row[:32], row[80:112], weight, 0, 1), weight))
            while len(nodes) > 1:
                nodes = [nodes[i] if i + 1 == len(nodes) else pair(nodes[i], nodes[i+1])
                         for i in range(0, len(nodes), 2)]
            value = nodes[0]
            for depth in range(3):
                p = 16 + depth * 40
                sibling = (proof[p:p+32], int.from_bytes(proof[p+32:p+40], "big"))
                value = pair(sibling, value) if offset >> (7 + depth) & 1 else pair(value, sibling)
            self.assertEqual(h("ChainRosterRoot.v1", 20747, 1000, *value, x, f), root)

    def test_weight_and_permutation_change_membership(self):
        root = self.start[-1][11]
        rows = self.rows.copy()
        rows[998] = (*rows[998][:-1], 2)
        with self.assertRaisesRegex(ValueError, "unrelated public roster"):
            list(pages(rows, 20746, root))
        with self.assertRaisesRegex(ValueError, "unrelated public roster"):
            list(pages(self.rows, 20747, root))
        rows[127], rows[128] = rows[128], rows[127]
        with self.assertRaisesRegex(ValueError, "invalid flags or key order"):
            tree(rows, 20746)


def pair(a, b):
    return h("MerkleSumNode.v1", *a, *b), a[1] + b[1]
