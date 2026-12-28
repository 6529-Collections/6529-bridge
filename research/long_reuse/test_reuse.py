"""Archive-free checks on the local experiment, its source pins and its comparisons."""

import json
import unittest
from hashlib import sha256
from pathlib import Path

from research.long_link.archive import PINS
from research.long_link.build import REC, ROOT
from .__main__ import common, experiment
from .build import HERE, READER, derive
from .run import HISTORY


class ReuseTests(unittest.TestCase):
    def test_exit_on_duplicate_insertion_point(self):
        anchor = "    /// Every accepted state change"
        for count in (0, 2):
            with self.assertRaises(ValueError):
                derive("import {StateFields}\n" + anchor * count)

    def test_pure_helper_is_pinned(self):
        pins = json.loads((HERE / "build.json").read_bytes())
        helper = (HERE / "ReuseHistory.sol.in").read_text(encoding="utf-8").encode()
        self.assertEqual(sha256(helper).hexdigest(), pins["sources"][READER])
        self.assertEqual(HISTORY, "0x" + pins["contracts"]["ReuseHistory"][1])
        self.assertIn("constant READER = " + HISTORY, (HERE / "reuse.sol.in").read_text())
        self.assertEqual(set(pins["sources"]), {REC, READER})

    def test_differential_covers_authority_and_output(self):
        row = dict(action="advance", sender=0, calldata="data", size=1, epoch=252, old=1992,
                   selected=2016, accepted=2016, root="root", weights=[3], masks=[1], logs=[2],
                   preview="result", new=5, changed=13, cleared=0)
        common([row], [row.copy()])
        for field in row:
            with self.assertRaisesRegex(ValueError, "different " + field):
                common([row], [{**row, field: None}])

    def test_recorded_costs_and_endpoints(self):
        doc = json.loads((HERE / "expected.json").read_bytes())
        self.assertEqual(doc["archive"], list(PINS["month"]))
        cases = doc["reports"]
        for field in ("day7", "day30", "losses"):
            self.assertEqual(cases["slim"][field], cases["rebuild"][field])
            self.assertEqual(cases["slim"][field], cases["reuse"][field])
        self.assertEqual(cases["rebuild"]["runtime"], cases["reuse"]["runtime"])
        self.assertEqual(cases["rebuild"]["logsSha256"], cases["slim"]["logsSha256"])
        for name, case in cases.items():
            self.assertEqual(case["restore"]["count"], 1 if name == "reuse" else 23)
            self.assertEqual(case["restore"]["changed"], 23)
            self.assertEqual(case["restore"]["new"], 0)
            for key, value in case["successful"].items():
                parts = ("first30", "day7Publication", "restore", "day30Publication")
                self.assertEqual(value, sum(case[p][key] for p in parts))
            self.assertEqual(case["setup"]["gas"], sum(row[2] for row in case["deployment"]))

    def test_never_write_into_checkout(self):
        for work in (ROOT, ROOT / "absent-reuse-work"):
            with self.assertRaisesRegex(ValueError, "outside the checkout"):
                experiment(work, Path("."), Path("."))
