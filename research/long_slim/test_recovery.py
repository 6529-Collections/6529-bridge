"""Fast controls for the plan, storage accounting and differential checks."""
import json
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from research.long_link.archive import Sparse
from research.long_link.build import ROOT
from .__main__ import run
from .build import cut
from .run import Reopen, compare, newer, sequence


class RecoveryTests(unittest.TestCase):
    def test_plan_only_advances_to_exact_endpoints(self):
        main = list(sequence(False))
        interrupted = list(sequence(True))
        self.assertEqual(main[:-1], interrupted[:30])
        self.assertEqual([epoch for epoch, stage in main if not stage], [1080])
        self.assertEqual([epoch for epoch, stage in interrupted if not stage],
                         [*range(252, 260), 1080, 1116])
        self.assertEqual(interrupted[38:61], main[7:-1])
        self.assertEqual(interrupted[-2], (1113, True))

    def test_year_routes_share_each_of_365_preparations(self):
        common = list(sequence(False, 365))
        longer = list(sequence(False, 366))
        self.assertEqual(common[:-1], longer[:365])
        self.assertEqual(common[-1], (13140, False))
        self.assertEqual(longer[-2:], [(13173, True), (13176, False)])
        self.assertEqual([epoch for epoch, _ in common[:-1]], list(range(33, 13140, 36)))
        for days, interrupted in ((367, False), (365, True), (364, False)):
            with self.assertRaisesRegex(ValueError, "unsupported route"):
                list(sequence(interrupted, days))

    def test_annual_records_cover_all_days(self):
        from research.long_link.archive import PINS

        annual = json.loads(Path(__file__).with_name("annual.json").read_bytes())
        self.assertEqual(annual["archive"], list(PINS["year"]))
        for days in (365, 366):
            case = annual[str(days)]
            original, slim = case["marker"], case["slim"]
            self.assertEqual(original["logsSha256"], slim["logsSha256"])
            self.assertEqual(original["stats"]["finalRoot"], slim["stats"]["finalRoot"])
            self.assertEqual(slim["stats"]["size"] - original["stats"]["size"], 2880 * days)
            for record in case.values():
                self.assertEqual(record["stats"]["count"], days + 1)
                self.assertEqual(record["stats"]["publishes"], 1)
                self.assertEqual(record["finalHeight"], days * 288)
                self.assertEqual(record["samples"][-1][0], days * 36)

    def test_builder_reopens_current_and_requested_successor(self):
        old = {20746, 20747}
        fresh = Reopen.__new__(Reopen)
        with patch.object(Sparse, "link", autospec=True) as parent:
            fresh.link(0, 33, old)
            parent.assert_called_once_with(fresh, 0, 33, set())
        self.assertEqual(old, {20746, 20747})

    def test_count_only_fresh_words(self):
        before = {"a": "0xa", "b": "0x0", "c": "0x3"}
        after = {"a": "0x5", "b": "0x1", "d": "0x4", "e": "0x0"}
        self.assertEqual(newer(before, after), 2)
        self.assertEqual(newer(after, before), 1)

    def test_refuse_missing_or_ambiguous_source(self):
        for text in ("x", "xyx", "yx"):
            with self.assertRaises(ValueError):
                cut(text, "x", "y", "replacement")

    def test_reject_existing_or_checkout_directory(self):
        for work in (ROOT, ROOT / "absent-slim-work"):
            with self.assertRaisesRegex(ValueError, "outside the checkout"):
                run(work, Path("."), Path("."))

    def test_cost_rows_cover_the_same_inputs(self):
        def read(label):
            return json.loads(Path(__file__).with_name(label).read_bytes())

        prague = read("monthly.json")["month"]
        simulation = read("amsterdam.json")
        self.assertEqual(simulation["callsSha256"], prague["slim"]["callsSha256"])
        self.assertEqual(simulation["endpoint"], prague["slim"]["stats"]["finalRoot"])
        for lane, case in prague.items():
            updates = simulation["successful"][lane]
            self.assertEqual(updates["inputBytes"], case["stats"]["size"])
            self.assertEqual(updates["newSlots"], case["stats"]["new"])
            self.assertEqual(updates["gasUsed"], simulation["preparations"][lane]["gasUsed"]
                             + simulation["publication"][lane]["gasUsed"])
            self.assertEqual(updates["stateGas"], updates["newSlots"] * 97920)
        for series, total in (("slimGasByUpdate", "successful"), ("slimDuplicateGas", "duplicates")):
            self.assertEqual(len(simulation[series]), len(prague["slim"]["updates"]))
            self.assertEqual(sum(simulation[series]), simulation[total]["slim"]["gasUsed"])

    def test_event_and_participation_comparison(self):
        row = dict(epoch=252, old=1992, selected=2016, accepted=2016, root="checkpoint",
                   weights=[5, 6, 6, 0], masks=[63] * 5, logs=[1, 2], preview="result")
        original = {"stats": {"finalRoot": "checkpoint"}, "rows": [row]}
        compare(original, deepcopy(original))
        for field in row:
            changed = deepcopy(original)
            changed["rows"][0][field] = None
            with self.assertRaisesRegex(ValueError, "divergent"):
                compare(original, changed)
