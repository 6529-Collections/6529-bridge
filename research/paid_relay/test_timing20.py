"""Regression checks for the measured 304 update and its archived witness."""
import copy
import json
import unittest

from research.indexed.compile_lab import HERE, digest, verified
from .clock20 import REFERENCE, PINS20, tree
from .ordered20 import ordered
from .proving_cost import JOBS, JOBS_SHA, restore
from .timing20 import EVIDENCE, budget, summary, validate
from .trial import fixtures


class StopwatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run_data = json.loads(EVIDENCE.read_bytes())
        cls.plan = json.loads(verified(JOBS, JOBS_SHA))

    def test_cold_elapsed(self):
        report = summary(self.run_data)
        self.assertEqual(report["prefixJobs"], 64)
        self.assertEqual(report["handoffUs"], 73)
        self.assertEqual(report["coldUs"], report["inputUs"] + report["prefixUs"] + report["suffixUs"])
        self.assertEqual(report["suffixUs"], report["newTreeUs"] + report["finalUs"])
        self.assertLess(sum(report["stagesUs"].values()), report["finalUs"])

        for kind, seconds in (("scheduled", 4440), ("accelerated", 2039), ("early", 5400)):
            self.assertTrue(budget((seconds - 1) * 1_000_000)[kind]["eligible"])
            self.assertFalse(budget((seconds - 1) * 1_000_000 + 1)[kind]["eligible"])

    def test_incomplete_tree(self):
        for mutation in ("omit", "duplicate", "move", "threads", "clock", "lane", "dependency"):
            change = copy.deepcopy(self.run_data)
            rows = change["rows"]
            if mutation == "omit":
                rows.pop()
            elif mutation == "duplicate":
                rows[-1] = rows[-2]
            elif mutation == "move":
                change["cutUs"] = change["inputUs"] + 1
            elif mutation == "threads":
                rows[-1][2] = 4
            elif mutation == "clock":
                rows[0][4] = rows[0][3]
            elif mutation == "lane":
                rows[1][1] = rows[0][1]
                rows[1][3] = rows[0][3]
            else:
                rows[-2][0], rows[-1][0] = rows[-1][0], rows[-2][0]
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate(change)

    def test_uncompressed_reference(self):
        spec = json.loads(verified(HERE / "cached.json", self.plan["manifests"]["cached"]))
        nodes = tree(spec, None)
        stage, confirm = fixtures(spec["tests"]["two"]["steps"][-1])
        page = nodes[4096*32:]
        proof = restore(stage, confirm, page)
        self.assertEqual((digest(proof), len(proof)), (REFERENCE, 125364))
        with self.assertRaisesRegex(ValueError, "fixed root"):
            restore(stage, confirm, page[:-1] + bytes([page[-1] ^ 1]))

    def test_page_profile_limits(self):
        data = (HERE / "P128WhirModule.sol").read_bytes().replace(b"PAGE_BITS = 9;", b"PAGE_BITS = 12;")
        for depth in (9, 13, 15, 17):
            with self.assertRaisesRegex(ValueError, "page depth"):
                ordered(data, depth)
        for depth in (12, 14, 16):
            self.assertIn("ordered" + str(depth), PINS20)
            self.assertIn(b"if (fixedPage(i)!=store)", ordered(data, depth))
        with self.assertRaisesRegex(ValueError, "verifier drift"):
            ordered(data.replace(b"fixedPage[i]=store;", b""), 12)
