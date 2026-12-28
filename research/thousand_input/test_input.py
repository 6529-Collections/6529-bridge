"""Synthetic canonical wire checks. No enrollment, signatures or EVM calls."""

import unittest
from hashlib import sha256
from io import BytesIO

from eth_hash.auto import keccak

from reader.codec import u
from research.seats_input.frame import body as sections

from .codec import body, item, mask, parse_body, parse_item, participation
from .source import compare_stream
from .tally import timely
from .wire import batches, call, payloads, readback, selector

V = u(311) + bytes(144)
W = V[:-1] + b"\x01"
X = u(312) + bytes(144)
C = bytes(128)


class WireTests(unittest.TestCase):
    def test_full_cohort_calldata_limit(self):
        for seats, cap in [(1000, 48), (2000, 46), (4096, 39)]:
            voters = list(range(0, seats, 8))
            raw = bytes(2264)
            args = bytes(32), voters, [keccak(raw)] * len(voters), [raw] * len(voters)
            first = batches(*args, cap, seats=seats)[0]
            self.assertEqual(
                len(call("votes", first)), 260 + 64 * len(voters) + 2336 * cap
            )
            with self.assertRaisesRegex(ValueError, "page size"):
                batches(*args, cap + 1, seats=seats)
            data, _ = body(C, [(V, i) for i in voters], seats)
            self.assertEqual(len(data), 314 + len(voters))
            self.assertEqual(parse_body(data, seats)[1], [(V, i) for i in voters])

    def test_independent_raw_archives(self):
        rows = [b"one", b"two"]
        raw = b"\0\0\0\x03one\0\0\0\x03two"
        pin = sha256(raw).hexdigest()
        compare_stream(BytesIO(raw), rows, pin)
        for wrong in (raw[:-1], raw + b"\0", b"\xff" * 4 + raw[4:], raw[7:] + raw[:7]):
            with self.assertRaises(ValueError):
                compare_stream(BytesIO(wrong), rows, pin)
        with self.assertRaisesRegex(ValueError, "archive"):
            compare_stream(BytesIO(raw), rows, "0" * 64)

    def test_staged_order_with_placeholder_arguments(self):
        # Only ABI shape is under test. These fields do not represent native proofs.
        zero = bytes(32)

        def state(slot):
            return (zero, 2, slot, 0, 0, *([zero] * 8), 0, zero, zero, zero)

        data = {
            "meta": (
                (state(296), zero),
                (state(311), zero),
                zero,
                [b""] * 4,
                [b""] * 6,
                [zero],
            ),
            "frames": [],
            "roots": {i: u(i, 32) for i in range(311, 321)},
            "votes": {},
        }
        for slot in range(312, 321):
            n = 124 if slot == 312 else 125
            signature = bytes(2264)
            data["votes"][slot] = [signature] * n
            data["frames"].append(
                (
                    state(slot),
                    1,
                    zero,
                    signature,
                    signature,
                    list(range(n)),
                    [keccak(signature)] * n,
                    b"",
                )
            )
        calls = list(payloads(data))
        self.assertEqual(
            [r[0] for r in calls],
            ["begin"] + ["openFrame", "votes", "votes", "votes"] * 9,
        )
        for method, slot, raw in calls:
            values = readback(method, raw)
            if method == "begin":
                self.assertEqual(values[0][1][0][2], 311)
            elif method == "openFrame":
                self.assertEqual(values[0], data["roots"][slot - 1])
            else:
                self.assertEqual(values[0], data["roots"][slot])
        expected = 4 + 32 * (5 + 3 + 2 * 125 + 42 * (2 + 71))
        self.assertEqual(max(len(r[2]) for r in calls), expected)

    def test_boundary_participation(self):
        for epoch in (37, 38, 39):
            cohorts = [list(range(i, 1000, 8)) for i in range(8)]
            if epoch == 38:
                cohorts[-1].pop(0)
            frames = {
                epoch * 8 + 1 + i: (None,) * 5 + (c,) for i, c in enumerate(cohorts)
            }
            before, late = timely(frames, epoch)
            self.assertEqual(
                (before.bit_count(), late.bit_count()),
                (875, 124 if epoch == 38 else 125),
            )
            self.assertEqual(before & late, 0)
            self.assertTrue(before & (1 << 998))
            self.assertTrue(late & (1 << 999))
            cohorts[-1][-1] = 998
            with self.assertRaisesRegex(ValueError, "boundary cohort"):
                timely(frames, epoch)
            cohorts[1][0] = 0
            with self.assertRaisesRegex(ValueError, "duplicate timely"):
                timely(frames, epoch)

    def test_selectors(self):
        for method, expected in (
            ("begin", "ab1a4651"),
            ("openFrame", "c4335e87"),
            ("votes", "390433a5"),
        ):
            self.assertEqual(selector(method).hex(), expected)

    def test_signature_slices(self):
        head = bytes(32)
        for count in [124, 125]:
            indices = list(range(count))
            sigs = [u(i, 4) + bytes(2260) for i in indices]
            hashes = [keccak(s) for s in sigs]
            pages = batches(head, indices, hashes, sigs)
            self.assertEqual([p[1] for p in pages], [0, 42, 84])
            self.assertEqual([len(p[4]) for p in pages], [42, 42, count - 84])
            votes = []
            for page in pages:
                raw = call("votes", page)
                live, offset, voters, digests, signatures = readback("votes", raw)
                self.assertEqual((live, offset), (head, len(votes)))
                self.assertEqual((list(voters), list(digests)), (indices, hashes))
                votes.extend(signatures)
                with self.assertRaisesRegex(ValueError, "noncanonical"):
                    readback("votes", raw + b"\x00")
            self.assertEqual(votes, sigs)
            with self.assertRaisesRegex(ValueError, "different vote signature"):
                batches(head, indices, hashes, sigs[::-1])
            with self.assertRaisesRegex(ValueError, "page size"):
                batches(head, indices, hashes, sigs, 49)


class BodyTests(unittest.TestCase):
    def test_sparse_and_bitmap_crossover(self):
        short = list(range(61)) + [999]
        long = list(range(62)) + [999]
        self.assertEqual(
            item(V, short), b"SHV2" + V + u(62, 2) + b"".join(u(i, 2) for i in short)
        )
        self.assertEqual(
            item(V, long), b"SHV2" + V + u(63, 2) + mask(long).to_bytes(125, "little")
        )
        self.assertEqual(item(V, [8], 16)[158:], b"\x00\x01")
        for voters in ([0], short, long, list(range(125)), list(range(1000))):
            self.assertEqual(parse_item(item(V, voters)), (V, voters))

    def test_full_group(self):
        indices = list(range(0, 1000, 8))
        data, root = body(C, [(V, i) for i in reversed(indices)])
        self.assertEqual(len(data), 439)
        self.assertEqual(data[156:], b"SHV2" + V + u(125, 2) + bytes([1]) * 125)
        self.assertEqual(parse_body(data), (C, [(V, i) for i in indices]))
        self.assertEqual(sections(C, [data[156:]]), (data, root))
        self.assertEqual(parse_body(body(C, [])[0]), (C, []))

    def test_order_and_distinct_duty(self):
        pairs = [(X, 5), (V, 10), (W, 5), (V, 2)]
        data, _ = body(C, pairs)
        self.assertEqual(parse_body(data), (C, [(V, 2), (W, 5), (V, 10), (X, 5)]))
        self.assertEqual(data[156:314], b"SHV2" + V + u(2, 2))
        with self.assertRaisesRegex(ValueError, "repeated voter"):
            body(C, [(V, 5), (W, 5)])
        for group in (
            [item(W, [5]), item(V, [2])],
            [item(V, [1]), item(V, [2])],
            [item(V, [5]), item(W, [5])],
        ):
            with self.assertRaises(ValueError):
                parse_body(sections(C, group)[0])

    def test_bitmap_and_sparse_length(self):
        dense = item(V, list(range(125)))
        for bad in (
            b"SHV1" + dense[4:],
            dense[:-1],
            dense + b"\0",
            dense[:156] + u(126, 2) + dense[158:],
            dense[:156] + u(1, 2) + bytes(125),
            dense[:156] + bytes(2),
            dense[:156] + u(2, 2) + u(2, 2) + u(2, 2),
            item(V, [8], 12)[:158] + b"\0\x80",
        ):
            with self.assertRaises(ValueError):
                parse_item(bad, 12 if len(bad) == 160 else 1000)
        for indices in ([], [1000], [2, 1], [2, 2], [-1], [True]):
            with self.assertRaises(ValueError):
                item(V, indices)
        for bad in (
            bytes(145),
            body(C, [])[0] + b"\0",
            body(C, [(V, 1)])[0][:-1],
            body(C, [(V, 1)])[0] + b"x",
        ):
            with self.assertRaises(ValueError):
                parse_body(bad)

    def test_participation_width(self):
        bits = mask([0, 63, 64, 998, 999])
        self.assertEqual(participation(u(125, 4) + bits.to_bytes(125, "little")), bits)
        for bad in (u(124, 4) + bytes(125), u(125, 4) + bytes(126)):
            with self.assertRaisesRegex(ValueError, "participation length"):
                participation(bad)
        with self.assertRaisesRegex(ValueError, "padding"):
            participation(u(2, 4) + b"\0\x80", 12)
