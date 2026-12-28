"""Negative controls for successor encoding. No signature or deployment."""

from unittest import TestCase

from reader.codec import u
from research.thousand_prefix.pages import tree
from research.thousand_prefix.unit import sample

from .pages import stable, weight_pages


class Reweight(TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.old, _ = sample()
        cls.new = [(*row[:-1], i + 1) for i, row in enumerate(cls.old)]
        cls.root = tree(cls.new, 20747)[0]

    def test_encoded_weights(self):
        pages = list(weight_pages(self.old, self.new, self.root))
        self.assertEqual([len(w) for _, w, _ in pages], [1024] * 7 + [832])
        self.assertEqual(b"".join(w for _, w, _ in pages), b"".join(u(i + 1) for i in range(1000)))
        self.assertEqual({proof[:16] for _, _, proof in pages}, {u(500500) + bytes(8)})

    def test_stability(self):
        for i in (0, 127, 128, 999):
            for field, bad in enumerate((bytes(32), False, True, bytes(32), bytes(48), bytes(96), 0)):
                changed = self.new.copy()
                row = list(changed[i])
                row[field] = bad
                changed[i] = tuple(row)
                with self.assertRaisesRegex(ValueError, "membership"):
                    stable(self.old, changed)
        with self.assertRaisesRegex(ValueError, "electorate"):
            stable(self.old, self.new[:-1])

    def test_wrong_day_or_order(self):
        with self.assertRaisesRegex(ValueError, "unrelated"):
            list(weight_pages(self.old, self.new, tree(self.new, 20746)[0]))
        for i in (0, 127, 998):
            changed = self.new.copy()
            changed[i:i + 2] = reversed(changed[i:i + 2])
            with self.assertRaisesRegex(ValueError, "membership"):
                stable(self.old, changed)
