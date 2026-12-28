"""Remaining-frame encoding and commitment tests with small deterministic inputs."""

from unittest import TestCase

from eth_abi import decode, encode
from eth_hash.auto import keccak

from research.r20_compact.replay import evidence
from tools.r19.compact import POINT
from tools.r19.native_relay import FRAME, STATE

from .wire import remaining, require_match, tag, tail


def b(i):
    return i.to_bytes(32, "big")


def link(n):
    (fields,) = decode([STATE], bytes(17 * 32))
    frames = [(b(i + 1), fields, b"", b"", [], []) for i in range(n)]
    return (
        (b(1), fields),
        (b(2), fields),
        b"path",
        [],
        [],
        [b(i) for i in range(13)],
        frames,
    )


class Remaining(TestCase):
    def test_all_native_lengths_and_stops(self):
        for n in range(2, 9):
            origin = link(n)
            self.assertEqual(remaining(origin, 0), origin)
            for start in range(1, n):
                with self.subTest(n=n, start=start):
                    data = remaining(origin, start)
                    self.assertEqual(data[:2], origin[:2])
                    self.assertEqual(data[2], keccak(evidence(origin)))
                    self.assertEqual(data[3:6], ([], [], [b(8)]))
                    self.assertEqual(data[-1], origin[-1][start:])
                    self.assertEqual(require_match(data, origin, start), origin)
                    self.assertLess(len(evidence(data)), len(evidence(origin)))
                    self.assertEqual(
                        tail(origin, start),
                        keccak(
                            encode(
                                [POINT, POINT, "bytes", "bytes32[]"],
                                [
                                    *origin[:2],
                                    b(8),
                                    [
                                        keccak(encode([FRAME], [f]))
                                        for f in origin[-1][start:]
                                    ],
                                ],
                            )
                        ),
                    )

    def test_reordered_truncated_and_stale(self):
        a = link(7)
        sealed = remaining(a, 4)
        for candidate in [
            (*sealed[:-1], sealed[-1][::-1]),
            (*sealed[:-1], sealed[-1][1:]),
            (*sealed[:5], [b(7)], sealed[-1]),
            (*sealed[:2], b(8), *sealed[3:]),
            remaining(a, 3),
        ]:
            with self.assertRaisesRegex(ValueError, "unexpected remaining"):
                require_match(candidate, a, 4)

    def test_progress_tag(self):
        a = link(7)
        inputs = [
            (b(1), 4, b"memo", a),
            (b(2), 4, b"memo", a),
            (b(1), 5, b"memo", a),
            (b(1), 4, b"other", a),
            (b(1), 4, b"memo", link(8)),
        ]
        self.assertEqual(len({tag(*args) for args in inputs}), len(inputs))
        for stop in (0, 7, 8):
            with self.assertRaises(ValueError):
                tag(b(1), stop, b"memo", a)
