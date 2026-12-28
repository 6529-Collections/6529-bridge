"""Small, synthetic, unsigned tests for resumable public input submission."""

import json
import unittest
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from research.thousand_input.wire import LIMIT, VOTES, batches, call, readback

from .audit import floor
from .profiles import SIZES, Trial, receipt_count
from .resume import recover, same_tail

HEAD = bytes(range(32))
SIGNATURES = tuple(i.to_bytes(2, "big") + bytes(2262) for i in range(125))
INDICES = tuple(range(125))
DIGESTS = tuple(keccak(x) for x in SIGNATURES)
DATA = {"roots": {316: HEAD}, "voteCounts": [124] + [125] * 8}


class Pages:
    @staticmethod
    def calls(data, size):
        for page in batches(HEAD, INDICES, DIGESTS, SIGNATURES, size):
            yield "votes", 316, call("votes", page)


def position(offset, done=False):
    return encode(["uint64", "uint32", "bool"], [316, offset, done])


class RecoveryTests(unittest.TestCase):
    def test_sizes_cover_the_same_duties(self):
        common = list(Pages.calls(DATA, 42))
        for size in (32, 42, 48):
            same_tail(common, Pages.calls(DATA, size))

    def test_replacement_mid_page(self):
        for offset in (1, 32, 42, 48, 84, 124):
            for size in (32, 42, 48):
                with self.subTest(offset=offset, size=size):
                    pages = list(recover(Pages, DATA, size, HEAD, position(offset)))
                    if len(SIGNATURES) - offset <= 48:
                        expected = (
                            "votes",
                            316,
                            call(
                                "votes",
                                [HEAD, offset, INDICES, DIGESTS, SIGNATURES[offset:]],
                            ),
                        )
                        same_tail([expected], pages)
                    heads = [readback(method, data) for method, _, data in pages]
                    self.assertEqual(heads[0][1], offset)
                    self.assertTrue(all(0 < len(h[-1]) <= size for h in heads))
                    self.assertEqual(
                        tuple(sig for h in heads for sig in h[-1]), SIGNATURES[offset:]
                    )

    def test_reject_different_frame_or_progress(self):
        for head, status in (
            (bytes(32), position(42)),
            (HEAD, position(0)),
            (HEAD, position(125)),
            (HEAD, position(126)),
            (HEAD, position(42, True)),
            (HEAD, position(42) + bytes(1)),
            (HEAD, position(42)[:-1]),
        ):
            with self.assertRaises(ValueError):
                list(recover(Pages, DATA, 32, head, status))

    def test_reject_lost_or_reordered_work(self):
        rows = list(Pages.calls(DATA, 42))
        for other in (rows[1:], rows[:-1], rows + rows[:1], list(reversed(rows))):
            with self.assertRaises(ValueError):
                same_tail(rows, other)

    def test_profiles_are_distinct(self):
        self.assertEqual([Trial(n).version for n in (1000, 2000, 4096)], [8, 10, 11])
        for n in (6, 64, 2048):
            with self.assertRaises(ValueError):
                Trial(n)
        with self.assertRaises(ValueError):
            Trial(4096).calls(DATA, 42)

    def test_largest_application_envelope(self):
        # Match the 740-byte NIC witness in Trial 07. All bytes are synthetic.
        sigs = tuple(i.to_bytes(2, "big") + bytes(2262) for i in range(512))
        digests = tuple(keccak(s) for s in sigs)
        for n in (511, 512):
            for width in (38, 39):
                args = batches(
                    HEAD, tuple(range(n)), digests[:n], sigs[:n], width, seats=4096
                )[0]
                bare = call("votes", args)
                wrapped = 4 + len(
                    encode(
                        ["bytes", "bytes", "int128", "uint64"],
                        [encode(VOTES, args), bytes(740), 36, 1],
                    )
                )
                self.assertEqual(wrapped, len(bare) + 960)
                self.assertLessEqual(len(bare), LIMIT)
                self.assertEqual(width in SIZES[4096], wrapped <= LIMIT)
                if width == 39:
                    self.assertEqual(wrapped, 125092 - 64 * (512 - n))
        with self.assertRaises(ValueError):
            Trial(4096).calls(DATA, 39)

    def test_takeover_receipts(self):
        counts = [511] + [512] * 8
        for a, b, wanted in [
            (32, 32, 154),
            (32, 38, 145),
            (38, 32, 146),
            (38, 38, 136),
        ]:
            self.assertEqual(receipt_count(counts, a, b, True), wanted)
        for pop, sizes in SIZES.items():
            votes = [pop // 8 - 1] + [pop // 8] * 8
            for a in sizes:
                for b in sizes:
                    # The new sender resumes within its own page, then
                    # returns to its own ordinary page boundaries.
                    first = sum(len(range(0, n, a)) for n in votes[:4]) + 1
                    fifth = sum(start + b > a for start in range(0, votes[4], b))
                    later = sum(len(range(0, n, b)) for n in votes[5:])
                    self.assertEqual(
                        receipt_count(votes, a, b, True), 10 + first + fifth + later
                    )
                    self.assertEqual(
                        receipt_count(votes, a, b, False),
                        10 + sum(len(range(0, n, a)) for n in votes),
                    )

    def test_prague_floor(self):
        self.assertEqual(floor({"size": 4, "nonzero": 3, "gas": 21130}), 21130)
        with self.assertRaises(ValueError):
            floor({"size": 4, "nonzero": 3, "gas": 21129})

    def test_signed_reference(self):
        for seats, signatures in [(1000, 1142), (2000, 2267), (4096, 4625)]:
            with self.subTest(seats=seats):
                self.check_archive(seats, signatures)

    def check_archive(self, seats, signatures):
        path = Path(__file__).with_name(f"measurements-{seats}.json")
        runs = json.loads(path.read_bytes())
        self.assertEqual(len({r["selected"] for r in runs}), 1)
        self.assertEqual(len({r["state"] for r in runs}), 1)
        self.assertEqual(len({r["linkSha256"] for r in runs}), 1)
        for r in runs:
            self.assertEqual(r["seats"], seats)
            self.assertEqual(r["signatures"], signatures)
            self.assertLessEqual(r["metrics"]["maxBytes"], LIMIT)
            self.assertLess(r["metrics"]["maxGas"], 16000000)
            self.assertEqual(
                r["metrics"]["update"]["calls"],
                receipt_count(
                    [seats // 8 - 1] + [seats // 8] * 8,
                    r["size"],
                    r["handoff"]["size"],
                    True,
                ),
            )
            self.assertEqual(r["metrics"]["refusals"]["calls"], 21)
            self.assertEqual(
                r["handoff"]["after"] + r["handoff"]["calls"],
                r["metrics"]["update"]["calls"],
            )
            self.assertEqual(
                r["weights"]["38"] + r["late"]["312"] + r["absentWeight"],
                r["weights"]["37"],
            )
            self.assertEqual(r["weights"]["39"] + r["late"]["320"], r["weights"]["37"])
