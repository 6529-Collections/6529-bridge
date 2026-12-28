"""Domain binding for the isolated catch-up variants."""

from unittest import TestCase
from unittest.mock import patch

from .build import VERSIONS
from .progress import scope

STABLE = tuple(v for v in VERSIONS if v >= 32)


def key(version=32, **changes):
    def b(n):
        return n.to_bytes(32, "big")

    args = {
        "controller": b(1)[12:],
        "pin": b(2),
        "cursor": (None, b(3)),
        "published": (None, b(4)),
        "through": 6047,
        "day": 20767,
        "roster": b(5),
        "weights": b(6),
        "link": b(7),
        "version": version,
    }
    args.update(changes)
    with patch("research.r20_catchup.progress.evidence", side_effect=lambda x: x):
        return scope(**args)


class Domain(TestCase):
    def test_publication(self):
        other = (None, b"p" * 32)
        for v in (30, 31):
            self.assertNotEqual(key(v), key(v, published=other))
        for v in STABLE:
            self.assertEqual(key(v), key(v, published=other))

    def test_remaining_inputs(self):
        changes = {
            "controller": b"c" * 20,
            "pin": b"p" * 32,
            "cursor": (None, b"s" * 32),
            "through": 6046,
            "day": 20766,
            "roster": b"r" * 32,
            "weights": b"w" * 32,
            "link": b"l" * 32,
        }
        keys = [key(v) for v in VERSIONS]
        for version in STABLE:
            keys.extend(key(version, **{k: v}) for k, v in changes.items())
        self.assertEqual(len(keys), len(set(keys)))

    def test_unknown(self):
        with self.assertRaises(ValueError):
            key(99)
