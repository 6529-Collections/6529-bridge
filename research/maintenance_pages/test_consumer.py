"""Synthetic captures are supplied explicitly. Tests never invoke a Validator or a network."""

import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path

from . import PAUSE, Reader, TemporaryUnavailable, check_ancestor, resume
from .rehearse import Clock, capture, run

BASE = EXTRA = DIGEST = None


class Timing(unittest.TestCase):
    def test_wait_from_completion_and_retry(self):
        clock = Clock()
        times = []

        def fetch(first, count, deadline):
            begin = clock.now()
            clock.sleep(0.75)
            times.append((begin, clock.now(), deadline, first, count))
            if len(times) == 2:
                raise TemporaryUnavailable
            return b"wire"

        reader = Reader(fetch, 30, now=clock.now, sleep=clock.sleep)
        for height in (1, 17):
            self.assertEqual(reader.read(height, 16), b"wire")
        self.assertEqual([t[3] for t in times], [1, 17, 17])
        self.assertEqual((reader.status.attempts, reader.status.retries), (3, 1))
        for end, next_time in zip([0, times[0][1], times[1][1]], times):
            self.assertGreaterEqual(next_time[0] - end, PAUSE)
            self.assertLessEqual(next_time[2] - next_time[0], 10.000001)

    def test_refuse_overdue_command_and_oversize(self):
        clock = Clock()

        def late(first, count, deadline):
            clock.at = deadline
            return b"late"

        reader = Reader(late, 5, now=clock.now, sleep=clock.sleep)
        with self.assertRaises(ValueError):
            reader.read(1, 17)
        with self.assertRaises(TimeoutError):
            reader.read(1, 16)
        with self.assertRaises(TimeoutError):
            reader.read(1, 16)
        self.assertEqual(reader.status.attempts, 1)
        self.assertFalse(reader.status.complete)

    def test_only_explicit_unavailability_retries(self):
        for error, count in (
            (TemporaryUnavailable, 3),
            (TimeoutError, 1),
            (ValueError, 1),
            (OSError, 1),
        ):
            clock = Clock()

            def stop(*_, failure=error):
                raise failure()

            reader = Reader(stop, 12, now=clock.now, sleep=clock.sleep, retries=2)
            with self.assertRaises(error):
                reader.read(1, 1)
            self.assertEqual(reader.status.attempts, count)
            self.assertFalse(reader.status.complete)


class Captures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if BASE is None:
            raise unittest.SkipTest(
                "pass the sealed captures path to run offline data tests"
            )
        cls.old = capture(BASE, "nic-04")
        cls.new = capture(BASE, "proofnic-01")

    def test_frozen_ancestor_and_later_local_record(self):
        old, local = check_ancestor(self.old.record, self.new)
        self.assertNotEqual(old, local)
        self.assertEqual(
            old.hex(),
            "43a24b25662f90fc07125a0a3a0643610de3f0c4918561766504401e10076092",
        )
        with self.assertRaisesRegex(ValueError, "frozen record"):
            check_ancestor(self.new.record, self.new)
        with self.assertRaisesRegex(ValueError, "local continuation"):
            check_ancestor(
                self.old.record, replace(self.new, support=self.new.support[:-1])
            )

    def test_reuse_aligned(self):
        report = run(BASE)
        self.assertEqual(
            (report["retained_pages"], report["retained_blocks"]), (118, 1888)
        )
        self.assertEqual(
            (report["fetched_pages"], report["fetched_blocks"]), (189, 3023)
        )
        self.assertEqual((report["support_pages"], report["support_blocks"]), (2, 19))
        self.assertEqual(
            report["sha256"]["pages.jsonl"],
            "9f5ccae290067263e404f207888d447c873b8676ed91dee85023195512fda811",
        )

    def test_resume_at_partial_endpoint(self):
        clock = Clock()
        calls = []

        def pause(first, count, deadline):
            calls.append((first, count))
            raise TemporaryUnavailable

        reader = Reader(pause, 10, now=clock.now, sleep=clock.sleep, retries=0)
        with self.assertRaises(TemporaryUnavailable):
            resume(self.old, self.new.record, reader)
        self.assertEqual(calls, [(1896, 16)])
        self.assertEqual(reader.status.retained_pages, 119)
        self.assertFalse(reader.status.complete)
        if EXTRA is not None:
            report = run(BASE, extra=EXTRA, digest=DIGEST)
            self.assertEqual(
                (report["retained_pages"], report["retained_blocks"]), (119, 1895)
            )
            self.assertEqual(
                (report["fetched_pages"], report["fetched_blocks"]), (189, 3016)
            )
            self.assertEqual(report["attempts"], 191)
            self.assertEqual(report["sha256"]["pages.jsonl"], DIGEST)

    def reject(self, previous, record, lines, expected):
        clock = Clock()
        pending = iter(lines)

        def fetch(*_):
            return next(pending)

        reader = Reader(fetch, 300, now=clock.now, sleep=clock.sleep)
        with self.assertRaisesRegex(ValueError, expected):
            resume(previous, record, reader, aligned=True)
        self.assertFalse(reader.status.complete)

    def test_old_pages_and_target_independently_checked(self):
        self.reject(self.old, self.old.record, [], "frozen record")
        self.reject(
            replace(self.old, pages=self.old.pages[:-1]),
            self.new.record,
            [],
            "old archive",
        )
        self.reject(replace(self.old, support=()), self.new.record, [], "old archive")
        switched = (self.old.pages[1], self.old.pages[0], *self.old.pages[2:])
        self.reject(replace(self.old, pages=switched), self.new.record, [], "height")
        self.reject(
            replace(self.old, support=self.old.pages[:1]), self.new.record, [], "height"
        )

    def test_later_pages_refuse_gaps_reordering_and_wrong_observation(self):
        self.reject(self.old, self.new.record, self.new.pages[119:], "overlap")
        self.reject(self.old, self.new.record, self.old.support, "page observation")
        line = self.new.pages[118]
        self.reject(self.old, self.new.record, [line[:-1]], "one complete page")
        # Corrupt only copies used for expected refusals. These are never saved.
        page = json.loads(line)
        for index, offset, message in (
            (0, 124, "overlap"),
            (7, 60, "parent"),
            (7, 8, "chain"),
            (7, 43, "rule"),
            (7, 390, "frozen target"),
        ):
            raw = bytearray.fromhex(page["blocks"][index][2:])
            raw[offset] ^= 1
            broken = line.replace(
                page["blocks"][index].encode(), ("0x" + raw.hex()).encode()
            )
            self.reject(
                self.old, self.new.record, (broken, *self.new.pages[119:]), message
            )
        self.reject(
            self.old,
            self.new.record,
            (*self.new.pages[118:], *self.new.support[::-1]),
            "support page length",
        )


if __name__ == "__main__":
    if len(sys.argv) not in (2, 4):
        raise SystemExit("expected CAPTURES [SEALED_RESUME_PAGES SHA256]")
    BASE = Path(sys.argv[1])
    if len(sys.argv) == 4:
        EXTRA, DIGEST = sys.argv[2:]
    unittest.main(argv=sys.argv[:1], verbosity=2)
