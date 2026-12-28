"""Exact boundaries, accounting and missing observations."""

import json
from unittest import TestCase

from eth_abi import decode, encode

from . import native_daily, validator_window
from .delivery_budget import BASE, BLOCK_PERIOD, local_runs, measurements, projection, study


class Funding(TestCase):
    @staticmethod
    def case(ages):
        return projection(ages, at_inclusion=164, lifetime=1200, reserve=60, period=BLOCK_PERIOD, gas=700001)

    def test_exact_cutoff_and_unused_payments(self):
        result = self.case([976, 976.1, 975])
        self.assertEqual(result["eligible"], 2)
        self.assertEqual(result["gas_per_eligible"], 1050002)
        self.assertEqual(result["gas_per_day"], 31500045)
        self.assertEqual(result["upper_coverage_pct"], 0.02)
        self.assertEqual(result["lifetime_to_span_period_s"], 3121)

    def test_no_usable_readings(self):
        result = self.case([977, 2000])
        self.assertEqual(result["late"], 2)
        self.assertIsNone(result["gas_per_eligible"])
        self.assertEqual(result["upper_coverage_pct"], 0)

    def test_bad_samples_are_not_dropped(self):
        for ages in ([], [-1], [0, None], [True], [float("inf")], [float("nan")]):
            with self.assertRaises(ValueError):
                self.case(ages)

    def test_invalid_local_run(self):
        rows = [dict(number=i, elapsed_us=30, after_signing_us=20, gas=40, bytes=10) for i in range(1, 9)]
        self.assertEqual(measurements(rows)["total_gas"], 320)
        for invalid in (rows[1:], rows[::-1], rows[1:] + rows[7:], rows[1:] + [dict(rows[-1], number=9, after_signing_us=31)]):
            with self.assertRaises(ValueError):
                measurements(invalid)

    def test_all_updates_reproduce_the_calldata_lengths(self):
        local = json.loads((BASE / "delivery.json").read_bytes())
        totals = local_runs(local)
        for name, rows in local.items():
            if name == "daily":
                _, steps = decode(native_daily.TYPES, native_daily.FIXTURE.read_bytes())
                types = [native_daily.DAY, native_daily.daily_wallet.HEADER, native_daily.VOTE]
                lengths = [4 + len(encode(types, step[:3])) for step in steps]
            else:
                data = (BASE / f"block-{name}.abi").read_bytes()
                frame = validator_window.FRAME
                _, frames = decode([validator_window.START, frame + "[8]"], data)
                lengths = [4 + len(encode([frame], [step])) for step in frames]
            self.assertEqual(lengths, [r["bytes"] for r in rows])
            self.assertEqual(sum(lengths), totals[name]["total_bytes"])
        del local["daily"]
        with self.assertRaisesRegex(ValueError, "five signing runs"):
            local_runs(local)

    def test_costs_and_availability_are_different(self):
        cases = study()["budget_examples"]
        self.assertEqual(len(cases), 15)
        block = {c["lifetime_s"]: c for c in cases if c["service"] == "nic-native"}
        self.assertEqual([r["eligible"] for r in block.values()], [0, 0, 59, 120, 120])
        self.assertEqual(block[1800]["upper_coverage_pct"], 30.77)
        self.assertEqual(block[1800]["lifetime_to_span_period_s"], 3321)
        self.assertEqual(block[1800]["amsterdam_floor_per_day"], 58102200)
        self.assertIsNone(block[180]["amsterdam_floor_per_eligible"])
        self.assertGreater(block[1200]["amsterdam_floor_per_eligible"], block[1800]["amsterdam_floor_per_eligible"])
