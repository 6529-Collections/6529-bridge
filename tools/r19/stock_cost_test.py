"""Offline checks using synthetic compact receipts and the historical poll fixture."""

from copy import deepcopy
from unittest import TestCase

from .stock_cost import (INTERVALS, STOCK_START, US, Policy, annual, availability, economics, lag,
                         rates, schedule, study)


def receipts():
    rows = []

    def add(action, gas, **fields):
        rows.append(dict(action=action, tx=str(len(rows)), gas=gas, size=100, nonzero=25, **fields))

    add("state-reader", 100)
    add("verifier", 900)
    old = 0
    for links, gas in (([2], 120), ([6], 80), ([330], 81), ([357], 110),
                       ([361], 82), ([717, 725], 188)):
        add("advance", gas, start=old, end=links[-1] * 8, links=links, buildMs=1.253)
        old = rows[-1]["end"]
    return dict(slotMs=30_000, source="synthetic", bootstrap="fixture", receipts=rows,
                totalGas=sum(r["gas"] for r in rows), totalSize=sum(r["size"] for r in rows))


class StockClock(TestCase):
    def test_round_forward_without_leaving_out_the_handover(self):
        cases = [schedule(minutes) for minutes in INTERVALS]
        self.assertEqual([c["calls"] for c in cases], [96, 48, 24, 6, 1])
        self.assertEqual([c["max_gap_s"] for c in cases], [960, 1920, 3600, 14400, 86400])
        self.assertEqual([c["max_rounding_s"] for c in cases], [180, 120, 0, 0, 0])
        for c in cases:
            self.assertEqual(c["routine"] + 1, c["calls"])
            self.assertEqual(c["roster"], 1)

    def test_measure_first_call_and_once_only_roster_load(self):
        profile = rates(Policy(), receipts())
        self.assertEqual(profile["setup"]["deployment"], 1000)
        self.assertEqual(profile["setup"]["initial_sync"], 120)
        self.assertEqual(profile["setup"]["combined"][0]["gas"], 188)
        self.assertEqual(profile["routine"]["observations"], 3)
        self.assertEqual(profile["routine"]["gas"], 81)
        self.assertEqual(profile["routine"]["generation_us"], 1253)
        self.assertEqual(profile["roster"]["gas"], 110)
        self.assertEqual(profile["roster"]["direct_data_floor"], 22750)

    def test_explicit_fallback_for_an_unobserved_day_change(self):
        data = receipts()
        data["receipts"] = data["receipts"][:4]
        data["totalGas"] = 1200
        data["totalSize"] = 400
        profile = rates(Policy(), data)
        self.assertEqual(profile["routine"]["origin"], "30s local")
        self.assertEqual(profile["roster"]["origin"], "300s proxy")

    def test_reject_missing_receipts_or_mixed_clocks(self):
        data = receipts()
        for key, bad in (("slotMs", 300000), ("totalGas", 10), ("totalSize", 9000)):
            with self.assertRaises(ValueError):
                rates(Policy(), {**data, key: bad})
        for field, bad in (("buildMs", float("nan")), ("tx", "1"), ("links", [358]),
                           ("start", 0), ("end", 51), ("nonzero", 101)):
            altered = deepcopy(data)
            altered["receipts"][3][field] = bad
            with self.assertRaises(ValueError):
                rates(Policy(), altered)

    def test_operating_cost_and_deficit_are_distinct(self):
        policy = Policy(preparation_wei=4, compute_wei_per_hour=3600 * US,
                        roster_wei=0, routine_wei=10**17)
        profile = rates(policy, receipts())
        unit = economics(profile, policy, 10, 1)
        self.assertEqual(unit["routine"]["prep_wei"], 8)
        self.assertEqual(unit["routine"]["compute_wei"], 2506)
        self.assertIsNone(unit["roster"]["break_even_price_wei"])
        result = annual(60, profile, policy, 10, 1)
        self.assertGreater(result["operator_net_wei"], 0)
        self.assertEqual(result["short_updates"], 365)
        self.assertEqual(result["uncovered_wei"], 365 * unit["roster"]["cost_wei"])
        self.assertEqual(result["operator_cost_wei"], result["operator_preparation_wei"]
                         + result["operator_compute_wei"] + result["operator_gas_wei"])

    def test_native_finality_evidence_poll_and_application_boundary(self):
        policy = Policy()
        result = lag(policy, rates(policy)["routine"], [959 * US, 959 * US + 1])
        self.assertEqual(result["inclusion_age_us"], 781 * US)
        self.assertEqual(result["usable"], 1)
        self.assertEqual(result["app_ready_p95_us"], 1800 * US + 1)
        baseline = study(policy, prices=[5_000_000_000])
        self.assertEqual(baseline["lag"]["routine"]["usable"], 52)
        recovery = baseline["prices"][0]["recovery"]
        self.assertEqual([item["calls"] for item in recovery], [1, 30, 365])
        self.assertEqual(recovery[-1]["gas"], 365 * recovery[0]["gas"])
        self.assertEqual(baseline["prices"][0]["cases"][1]["annual"][2]["updates"], 8760)

    def test_walk_reports_gaps_without_annualizing_failures(self):
        walk = dict(slotMs=30_000, source="synthetic", startHash=STOCK_START, mode="all",
                    epochs=[2, 4], steps=[{"epoch": 2}, {"epoch": 4}], eligibleEpochs=[2, 4],
                    stepCount=2, records=3, eligible=2, refused=1, reasons={"missing": 1},
                    missingRecords=[], handoverCount=0, endEpoch=4, firstUnsupported={"day": 20747})
        result = availability(walk)
        self.assertEqual(result["longest_observed_gap_s"], 480)
        self.assertTrue(result["blocked"])
        with self.assertRaises(ValueError):
            availability({**walk, "mode": "sparse"})
        with self.assertRaises(ValueError):
            study(Policy(), receipts(), {**walk, "source": "different"})

    def test_reject_bad_economic_inputs(self):
        with self.assertRaises(ValueError):
            Policy(generation_ms=True)
        with self.assertRaises(ValueError):
            schedule(10)
        for price, losses in ((0, 0), (-1, 1), (True, 0), (1, -1)):
            with self.assertRaises(ValueError):
                economics(rates(Policy()), Policy(), price, losses)
