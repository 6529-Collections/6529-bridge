"""Small checks for handoff discovery and the saved receipt totals."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tools.r19.compact import read

from . import schedule
from .source import Packed, choose


class SchedulerTests(unittest.TestCase):
    def inspect(self, published, prepared, target):
        v = Mock()
        scope = bytes([1]) * 32
        v.call.return_value = scope

        def query(_, day):
            d = day - schedule.BASE
            self.assertTrue(published < d <= target)
            if d <= prepared:
                return (288 * d - 24, scope, scope)
            return schedule.EMPTY

        with (
            patch.object(schedule, "state", return_value=(scope, published, ())),
            patch.object(schedule.rc, "progress", side_effect=query) as probe,
        ):
            plan = schedule.discover(v, target)
        self.assertLessEqual(probe.call_count, target.bit_length())
        return plan

    def test_prefix_search(self):
        for day in range(31):
            plan = self.inspect(0, day, 30)
            self.assertEqual(plan.prepared, day)
            self.assertEqual(plan.summary()["pending"], 31 - day)
        self.assertEqual(self.inspect(0, 12, 30).next, (465, True))
        self.assertEqual(self.inspect(0, 182, 365).next, (6585, True))
        self.assertEqual(self.inspect(0, 30, 7).next, (252, False))
        self.assertEqual(self.inspect(7, 7, 30).next, (285, True))
        self.assertEqual(self.inspect(30, 30, 30).next, None)
        self.assertEqual(self.inspect(30, 30, 7).summary()["pending"], 0)

    def test_rescans_after_publication(self):
        v = Mock()
        v.call.return_value = b"B"
        with (
            patch.object(schedule, "state", side_effect=[(b"A", 0, ()), (b"B", 7, ())]),
            patch.object(schedule.rc, "progress", return_value=schedule.EMPTY),
        ):
            plan = schedule.discover(v, 30)
        self.assertEqual(plan.scope, b"B")
        self.assertEqual(plan.next, (285, True))

    def test_bounded_churn(self):
        with (
            patch.object(schedule, "state", return_value=(b"A", 0, ())),
            patch.object(schedule.rc, "progress", return_value=schedule.EMPTY),
            self.assertRaisesRegex(ValueError, "kept changing"),
        ):
            schedule.discover(Mock(), 365)

    def test_no_source_or_wrong_digest(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            sources = [("split", root), ("packed", root)]
            attempts = []
            self.assertIsNone(choose(None, sources, attempts))
            self.assertEqual([x["status"] for x in attempts], ["unavailable"] * 2)
            with (
                patch.object(Path, "stat", return_value=Mock(st_size=87_210_508)),
                patch.object(Path, "read_bytes", return_value=b"not the archive"),
                self.assertRaisesRegex(ValueError, "different blocks.bin"),
            ):
                Packed(None, root)

    def test_unrecognized_artifact(self):
        with (
            patch.object(
                schedule, "read", return_value={"abi": [], "bytecode": {"object": "0x"}}
            ),
            self.assertRaisesRegex(ValueError, "unrecognized local build"),
        ):
            schedule.artifact(Path(), "RecoveryLink")

    def test_observed_receipts(self):
        month, year = read(Path(__file__).with_name("results.json"))
        for row, target, resume_day in [(month, 30, 12), (year, 365, 182)]:
            self.assertEqual(row["days"], target)
            self.assertEqual(row["resumed"]["preparedThrough"], resume_day)
            self.assertEqual(
                row["receipts"]["count"], row["excludingDeployment"]["calls"] + 2
            )
            self.assertEqual(row["refused"]["gas"], row["lateGas"] + row["staleGas"])
            self.assertEqual(
                row["success"]["gas"] + row["refused"]["gas"],
                row["excludingDeployment"]["gas"],
            )
        self.assertEqual(month["noSources"], "waiting")
        self.assertEqual(month["replan"]["firstNewDay"], 8)
        self.assertEqual(month["replan"]["cached"], 23)
        self.assertTrue(month["replan"]["retagRefused"])
        self.assertEqual(month["repeatDays8to30"]["calls"], 23)
        self.assertEqual([x["day"] for x in month["publications"]], [7, 30])
        self.assertEqual(year["success"]["gas"], year["baselineGas"])
        self.assertEqual(year["staleGas"], 0)
        self.assertEqual(year["replacement"]["calls"], 184)
