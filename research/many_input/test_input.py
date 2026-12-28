"""Offline size-bound checks on ABI-shaped placeholders, without signatures or keys."""

import unittest

from eth_hash.auto import keccak

from reader.codec import u
from research.thousand_input.codec import body, parse_body
from research.thousand_input.wire import call

from . import batches, readback
from .source import pins


class ProfileTests(unittest.TestCase):
    def test_reject_unknown_population(self):
        for wrong in (True, 1000.0, -1, 64, 2001, 4095, "4096"):
            with self.assertRaisesRegex(ValueError, "population"):
                pins(wrong)

    def test_grouped_boundaries(self):
        for size, groups in [
            (1000, (125,)),
            (2000, (125, 125)),
            (4096, (170, 171, 171)),
        ]:
            indices = list(range(7, size, 8))
            self.assertEqual(len(indices), sum(groups))
            vote = u(311) + bytes(144)
            members = indices[1:]
            # A single SHV2 item covers all committees assigned to the same native statement.
            pairs = [(vote, index) for index in members]
            raw, _ = body(bytes(128), pairs, size)
            self.assertEqual(len(raw), 314 + size // 8)
            self.assertEqual(parse_body(raw, size)[1], pairs)
            self.assertEqual(raw[148:152], u(1, 4))
            with self.assertRaisesRegex(ValueError, "repeated voter"):
                body(bytes(128), pairs + [pairs[-1]], size)

    def test_staged_bytes(self):
        for size, cap, maximum, expected in (
            (1000, 48, 83012, 46),
            (2000, 46, 91012, 82),
            (4096, 39, 107780, 154),
        ):
            count = 10  # One metadata payload plus nine frame payloads.
            for n in (size // 8 - 1, size // 8):
                placeholder = bytes(2264)
                args = (
                    bytes(32),
                    list(range(size - n, size)),
                    [keccak(placeholder)] * n,
                    [placeholder] * n,
                )
                pages = batches(*args, 32, seats=size)
                count += len(pages) * (1 if n < size // 8 else 8)
                raw = call("votes", pages[0])
                self.assertEqual(len(raw), maximum - (64 if n < size // 8 else 0))
                self.assertEqual(readback("votes", raw)[2][-1], size - 1)
                with self.assertRaisesRegex(ValueError, "page size"):
                    batches(*args, cap + 1, seats=size)
            self.assertEqual(count, expected)
