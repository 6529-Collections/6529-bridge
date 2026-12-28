"""Conformance checks for the illustrative migration schedule."""

from dataclasses import replace
from itertools import combinations
from unittest import TestCase

from .migration_policy import Checkpoint, Evidence, Reading, read, scenarios


class MigrationTest(TestCase):
    tip = Checkpoint(5, 3, "next", "r5", 500)
    current = Evidence(tip, frozenset(), frozenset("ABE"))

    def test_rehearsal(self):
        expected = {
            "voluntary": ("provisional", 120), "overlap": ("paired", 100),
            "rotation": ("insufficient", 80), "outage": ("unavailable", 0),
            "restart": ("superseded", 0), "retirement": ("insufficient", 80),
            "legacy_retry": ("insufficient", 0), "resumed": ("pq_only", 110),
            "late_delivery": ("outside_window", 0),
        }
        self.assertEqual(scenarios(), {k: Reading(*v, 120) for k, v in expected.items()})

    def test_separate_quorums_do_not_pair(self):
        tip = Checkpoint(2, 2, "first", "r2", 250)
        work = Evidence(tip, frozenset("ABD"), frozenset("ABC"))
        self.assertEqual(read(2, 250, tip, work), Reading("insufficient", 75, 120))

    def test_rotation_reweights_and_removes_departed_seats(self):
        tip = Checkpoint(3, 2, "next", "r3", 300)
        seats = frozenset("ABCDE")
        self.assertEqual(read(3, 300, tip, Evidence(tip, seats, seats)),
                         Reading("insufficient", 80, 120))

    def test_every_classical_subset_is_irrelevant_after_retirement(self):
        for epoch in (4, 5):
            tip = replace(self.tip, epoch=epoch)
            for size in range(6):
                for seats in combinations("ABCDE", size):
                    old = frozenset(seats)
                    for pq in ("", "ABC", "ABCDE"):
                        with self.subTest(epoch=epoch, seats=seats, pq=pq):
                            work = Evidence(tip, old, frozenset(pq))
                            result = read(epoch, 500, tip, work)
                            self.assertEqual(result, read(epoch, 500, tip,
                                                         replace(work, classical=frozenset())))
                            if epoch == 4 or pq != "ABCDE":
                                self.assertEqual(result.status, "insufficient")

    def test_restart_requires_current_policy_and_exact_source(self):
        for change in (dict(version=2), dict(cohort="first"), dict(epoch=4)):
            stale = replace(self.tip, **change)
            cached = replace(self.current, checkpoint=stale)
            self.assertEqual(read(5, 501, stale, cached).status, "wrong_schedule")
        newer = replace(self.tip, root="updated")
        self.assertEqual(read(5, 501, newer, self.current).status, "superseded")
        self.assertEqual(read(6, 501, self.tip, self.current).status, "unknown_policy")
        self.assertEqual(read(5, 501, self.tip, None).status, "unavailable")

    def test_source_clock_cannot_be_refreshed_by_delivery(self):
        for now in (499, 681):
            self.assertEqual(read(5, now, self.tip, self.current).status, "outside_window")
        self.assertEqual(read(5, 680, self.tip, self.current).status, "pq_only")
