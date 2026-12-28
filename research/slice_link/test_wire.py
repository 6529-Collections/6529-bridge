"""Compact ABI tests using arbitrary byte strings, without signature authentication."""

import unittest

from eth_hash.auto import keccak

from research.thousand_input import wire as original

from . import wire


def cohort(n, missed):
    indices = tuple(range(8 if missed else 0, n, 8))
    strings = tuple(i.to_bytes(2, "big") + bytes(2262) for i in indices)
    hashes = tuple(keccak(s) for s in strings)
    return (bytes(32), indices, hashes, strings), (None,) * 5 + (indices, hashes)


class CompactTest(unittest.TestCase):
    def test_every_page_matches_original(self):
        for seats in (1000, 2000, 4096):
            for missed in (True, False):
                with self.subTest(seats=seats, missed=missed):
                    source, frame = cohort(seats, missed)
                    full = original.batches(*source, 32, seats=seats)
                    pages = list(wire.batches(*source))
                    self.assertEqual(len(pages), (len(source[1]) + 31) // 32)
                    for expected, page in zip(full, pages, strict=True):
                        raw = wire.call("votes", page)
                        args = wire.readback("votes", raw)
                        self.assertEqual(wire.expand(args, frame), expected)
                        self.assertLess(len(raw), len(original.call("votes", expected)))
                        self.assertLessEqual(len(raw), 73220)

    def test_offsets_hashes_and_bit_order(self):
        source, frame = cohort(4096, True)
        pages = list(wire.batches(*source))
        head, start, digests, payload = pages[-1]
        self.assertEqual(len(payload), 31 * 2266)
        self.assertEqual(payload[-2266:-2264], (4088).to_bytes(2, "big"))
        for offset, claims, data in (
            (0, digests, payload),
            (start-1, digests, payload),
            (start, digests[::-1], payload),
            (start, digests[:-1], payload),
            (start, digests, payload[:-1]),
            (start, digests, payload + bytes(2266)),
            (start, digests, payload[1::-1] + payload[2:]),
            (start, digests, payload[:-1] + bytes([1])),
            (start, digests, pages[0][-1][:len(payload)]),
        ):
            with self.assertRaises(ValueError):
                wire.expand((head, offset, claims, data), frame)

    def test_reject_bad_input_and_noncanonical_abi(self):
        source, _ = cohort(1000, False)
        head, indices, hashes, strings = source
        for bad in (indices[::-1], (indices[1], *indices[1:]), (*indices[:-1], 1000)):
            with self.assertRaises(ValueError):
                list(wire.batches(head, bad, hashes, strings))
        with self.assertRaises(ValueError):
            list(wire.batches(head, indices, hashes, strings[::-1]))
        raw = wire.call("votes", next(wire.batches(*source)))
        with self.assertRaises(ValueError):
            wire.readback("votes", raw + bytes(32))
