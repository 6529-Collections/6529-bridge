import json
import unittest

from . import latency
from .proving_cost import JOBS


class LatencyTests(unittest.TestCase):
    def test_replace_only_the_terminal_job(self):
        result = latency.report()
        alternate = result["range"]
        self.assertEqual(alternate["proofBytes"], 140244)
        self.assertEqual(alternate["terminalMs"], 273875)
        self.assertEqual(alternate["cold"]["measuredMs"], 4816875)
        self.assertEqual(alternate["after296"]["measuredMs"], 4303390)
        self.assertEqual(alternate["gas"], dict(setup=53872700, first296=6372943, update304=5985079))
        self.assertEqual(alternate["through304Gas"], 66230722)
        for profile, scenarios in result["projections"].items():
            self.assertEqual(scenarios[0]["projectedMs"], result[profile]["after296"]["measuredMs"])
            for s in scenarios:
                self.assertLessEqual(s["simultaneousJobs"], s["workers"])
                self.assertLessEqual(s["peakReservedBytes"], s["memoryBytes"])
        for old, new in zip(*result["projections"].values(), strict=True):
            self.assertEqual(old["projectedMs"] - new["projectedMs"], 4042406 - 273875)

    def test_refuse_different_claim_public_input_or_stage_two(self):
        data = json.loads(JOBS.read_bytes())
        for key in ("claimSha256", "publicInput", "stage2"):
            archive = json.loads(latency.RANGE.read_bytes())
            if key == "claimSha256":
                archive["steps"][-1][key] = "00" * 32
            elif key == "publicInput":
                archive["terminal"][key].reverse()
            else:
                archive["archives"][key] = "00" * 32
            with self.subTest(key=key), self.assertRaises(ValueError):
                latency.range_jobs(data, archive)

    def test_memory_limit_serializes_independent_jobs_before_join(self):
        rows = [
            dict(label="old", ms=99, peakBytes=100, children=[], reused=True),
            dict(label="a", ms=9, peakBytes=4, children=["old"], reused=False),
            dict(label="b", ms=6, peakBytes=3, children=[], reused=False),
            dict(label="join", ms=2, peakBytes=5, children=["a", "b"], reused=False),
        ]
        self.assertEqual(latency.project(rows, 2, 7)["projectedMs"], 11)
        self.assertEqual(latency.project(rows, 1, 7)["projectedMs"], 17)
        self.assertEqual(latency.project(rows, 2, 6)["projectedMs"], 17)
        with self.assertRaisesRegex(ValueError, "memory"):
            latency.project(rows, 2, 4)
        with self.assertRaisesRegex(ValueError, "dependencies"):
            latency.project(rows[1:], 2, 7)
