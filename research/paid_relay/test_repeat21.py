"""Cross-check the returning prover's clocks and the locally accepted bytes."""
from copy import deepcopy
import json
import unittest

from research.indexed.compile_lab import verified
from .timing21 import REPEAT, REPEAT_SHA, RECEIPTS, RECEIPTS_SHA, summary


class RepeatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = json.loads(verified(REPEAT, REPEAT_SHA))
        cls.runs = json.loads(verified(RECEIPTS, RECEIPTS_SHA))

    def test_cache_and_lanes(self):
        report = summary(self.record, self.runs)
        self.assertEqual((report["prefixJobs"], report["freshJobs"]), (64, 344))
        self.assertEqual(report["returningUs"], report["inputUs"] + report["prefixUs"] + report["suffixUs"])
        for wrong in ("cache", "duplicate", "clock", "missing", "atomic"):
            data = deepcopy(self.record)
            if wrong == "cache":
                data["hits"].pop()
            elif wrong == "duplicate":
                data["hits"][0] = data["hits"][1]
            elif wrong == "clock":
                data["rows"][0][3] = data["cutUs"] - 1
            elif wrong == "missing":
                del data["rows"][-2]
            else:
                data["atomic"]["receiptElapsedUs"] = data["endUs"]
            with self.assertRaises(ValueError):
                summary(data, self.runs)

    def test_same_statement_per_installation(self):
        self.assertEqual(set(self.runs), {"12", "13", "14", "16"})
        self.assertEqual(len({x["publishedRoot"] for x in self.runs.values()}), 1)
        self.assertEqual(len({x["route"] for x in self.runs.values()}), 4)
        for row in self.runs.values():
            self.assertEqual(set(row["runs"]), {"archive", "cold", "returning"})
            self.assertLess(row["fixedPageGas"], row["setupGas"])
            for result in row["runs"].values():
                self.assertEqual(result["callBytes"], result["inlineBytes"] + 3320)
                if "skipped" in result:
                    self.assertGreater(result["callBytes"], 125000)
                    self.assertNotIn("paidGas", result)
                else:
                    self.assertLessEqual(result["callBytes"], 125000)
                    self.assertGreaterEqual(result["paidGas"], result["floor"])
                    self.assertEqual(result["refusals"], 60)
        altered = deepcopy(self.runs)
        altered["16"]["runs"]["returning"]["paidGas"] += 1
        with self.assertRaisesRegex(ValueError, "atomic receipt"):
            summary(self.record, altered)
