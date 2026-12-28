import json
import unittest

from research.indexed.compile_lab import HERE
from .proving_cost import JOBS, costs, price, report, restore
from .trial import fixtures


class ProvingCostTests(unittest.TestCase):
    def test_same_proof_across_all_four_routes(self):
        result = report()
        self.assertEqual(result["proofSha256"], "a0678a4a0780680e1c034e4c5d713f8504a47d26ecb095b7d822da2e1b70cca1")
        self.assertEqual(result["proofBytes"], 125364)
        self.assertEqual(result["cold"], dict(jobs=408, measuredMs=8585406, peakBytes=64682246144,
                                              billedSeconds=8586, dedicatedUsd="13.217670"))
        self.assertEqual(result["after296"], dict(jobs=344, measuredMs=8071921, peakBytes=64682246144,
                                                  billedSeconds=8072, dedicatedUsd="12.426396"))

    def test_one_minimum_and_one_rounding_for_the_run(self):
        row = dict(ms=10001, peakBytes=5)
        self.assertEqual(price([row])["billedSeconds"], 60)
        self.assertEqual(price([row] * 6)["billedSeconds"], 61)
        self.assertEqual(price([dict(ms=61000, peakBytes=1)])["billedSeconds"], 61)

    def test_wrong_program_page(self):
        case = json.loads((HERE / "choice.json").read_bytes())["tests"]["two"]
        page = bytearray((HERE / "fixtures/choice.bin").read_bytes())
        page[-1] ^= 1
        with self.assertRaisesRegex(ValueError, "fixed root"):
            restore(*fixtures(case["steps"][-1]), bytes(page))

    def test_duplicate_missing_or_repriced_work(self):
        data = json.loads(JOBS.read_bytes())
        rows = data["jobs"]
        for key, value, message in (("receiptSha256", rows[0]["receiptSha256"], "duplicate"),
                                    ("children", ["missing"], "prerequisite"),
                                    ("reused", True, "reuse"),
                                    ("ms", 1, "totals")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, message):
                costs({**data, "jobs": [*rows[:-1], {**rows[-1], key: value}]})
