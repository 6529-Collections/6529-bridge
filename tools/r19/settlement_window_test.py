"""Synthetic observation files. No live chain or provider required."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from .settlement_window import report


def header(height, timestamp):
    return dict(n=height, time=timestamp, hash=f"0x{height:064x}")


def poll(at, low, high=None):
    return dict(at=at, final=[low, high or low])


def result(row, at, final):
    return dict(row, finalizedAt=at, finalBlock=final, age=at - row["block"]["time"],
                sinceSeen=at - row["seen"])


class TimingTest(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write("started", dict(providers=["a", "b"], time=1000, interval=30,
                                   sampleEvery=60, duration=180))
        self.samples = [dict(block=header(40 + i, 1000 + 60*i), seen=1008 + 60*i, heads=[40 + i, 41 + i])
                        for i in range(3)]
        self.final = header(42, 1120)
        self.before = poll(1676, header(39, 988))
        self.after = poll(1736, self.final, header(43, 1132))
        self.rows("included", self.samples)
        self.rows("poll", [self.before, self.after])
        self.results = [result(row, 1736, self.final) for row in self.samples]

    def write(self, name, content):
        (self.root / (name + ".json")).write_text(json.dumps(content), encoding="ascii")

    def rows(self, name, rows):
        text = "".join(json.dumps(row) + "\n" for row in rows)
        (self.root / (name + ".jsonl")).write_text(text, encoding="ascii")

    def test_partial_then_completed_with_one_changed(self):
        initial = report(self.root)
        self.assertFalse(initial["finished"])
        self.assertEqual(initial["pending"], 3)
        self.assertIsNone(initial["block_to_poll_s"])
        self.rows("confirmed", self.results[::2])
        self.rows("changed", [self.results[1]])
        self.rows("unavailable", [dict(at=1706, kind="TimeoutError", status=None)])
        self.write("completed", dict(done=1740, included=3, accepted=2, pending=[], errors=1, changed=1))
        out = report(self.root)
        self.assertTrue(out["finished"])
        self.assertEqual([out[k] for k in ("confirmed", "changed", "pending", "unavailable_events")],
                         [2, 1, 0, 1])
        self.assertEqual(out["distinct_confirming_heads"], 1)
        self.assertEqual(out["unequal_final_heights"], 1)
        self.assertEqual(out["sample_span_s"], 120)
        self.assertEqual(out["poll_gap_s"]["max"], 60)
        self.assertEqual(out["confirmation_poll_gap_s"]["max"], 60)
        self.assertEqual(out["unbracketed"], 0)
        self.assertEqual(out["block_to_poll_s"], dict(min=616, median=676, p95=736, max=736))
        self.assertEqual(out["sighting_to_poll_s"]["median"], 668)
        self.assertEqual([row["count"] for row in out["modeled_usable"]], [0, 0, 2, 1, 2, 2, 2, 2])

    def test_unobserved_and_pending_at_stop(self):
        self.rows("included", self.samples[:1])
        self.rows("unavailable", [dict(at=1737, kind="TimeoutError", status=None)])
        self.write("completed", dict(done=1740, included=1, accepted=0, pending=self.results[:1],
                                     errors=1, changed=0))
        out = report(self.root)
        self.assertEqual((out["unobserved"], out["pending"], out["confirmed"]), (2, 1, 0))

    def test_delayed_poll_requires_recorded_interruption(self):
        self.rows("poll", [self.before, self.after, poll(1766, self.final)])
        self.rows("confirmed", [result(self.samples[0], 1766, self.final)])
        with self.assertRaisesRegex(ValueError, "late poll"):
            report(self.root)
        self.rows("unavailable", [dict(at=1738, kind="TimeoutError", status=None)])
        out = report(self.root)
        self.assertEqual(out["block_to_poll_s"]["min"], 766)
        self.assertEqual(out["delayed_assignments"], 1)
        self.assertEqual(out["assignment_delay_s"]["max"], 30)

    def test_missing_poll_and_inconsistent_age(self):
        for row in (result(self.samples[0], 1735, self.final),
                    dict(self.results[0], age=735),
                    dict(self.results[0], sinceSeen=float("nan")),
                    dict(self.results[0], seen=1010),
                    dict(self.results[0], finalBlock=header(43, 1132))):
            self.rows("confirmed", [row])
            with self.assertRaises(ValueError):
                report(self.root)

    def test_reject_finalized_hash_conflict(self):
        other = dict(self.final, hash="0x" + "f" * 64)
        self.rows("poll", [poll(1736, self.final, other)])
        with self.assertRaisesRegex(ValueError, "conflicting finalized"):
            report(self.root)
        self.rows("poll", [poll(1736, other)])
        self.rows("confirmed", [result(self.samples[2], 1736, other)])
        with self.assertRaisesRegex(ValueError, "disagrees"):
            report(self.root)

    def test_missing_logs_and_duplicate_disposition(self):
        self.write("completed", dict(done=1740, included=3, accepted=3, pending=[], errors=0, changed=0))
        self.rows("confirmed", self.results[:2])
        with self.assertRaisesRegex(ValueError, "incomplete observation"):
            report(self.root)
        self.rows("confirmed", self.results)
        self.rows("changed", self.results[:1])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            report(self.root)

    def test_no_rounding_before_expiry(self):
        self.rows("poll", [poll(1736.0001, self.final)])
        self.rows("confirmed", [result(self.samples[0], 1736.0001, self.final)])
        out = report(self.root)
        self.assertEqual(out["block_to_poll_s"]["max"], 736)
        self.assertEqual(out["unbracketed"], 1)
        self.assertEqual(out["modeled_usable"][2], dict(window_s=900, use_s=0, count=0))
