import unittest
import json
from pathlib import Path

from .emissions import windows

from .emissions import (BPS, PERIOD_DAYS, R0, SUPPLY_CAP, TAIL, TAIL_FROM_DAY, UNIT,
                        day_issuance, issued_before, scenario, split)


class EmissionsTest(unittest.TestCase):
    def test_validator_fixtures(self):
        rows = json.loads(Path(__file__).with_name("issue_vectors.json").read_bytes())
        self.assertEqual(len(rows), 15)
        for row in rows:
            with self.subTest(case=row["name"]):
                bps = 0 if row["name"] == "disabled" else 10
                r = {k: int(v) for k, v in row.items() if k != "name"}
                held = r["reserveBefore"] + r["committedBefore"]
                got = split(r["relativeDay"], r["issuedBefore"], bps, held, 60000 * UNIT)
                self.assertEqual(got, dict(total=r["D"], bridge=r["B"], proposer=r["proposerBudget"],
                                           voter=r["voterBudget"]))
                self.assertEqual(r["issuedBefore"] + r["earned"] + got["bridge"], r["issuedAfter"])
                parts = windows(r["reserveBefore"] + got["bridge"])
                self.assertEqual((parts[0], parts[-1]), (r["window0"], r["window5"]))
                self.assertEqual(sum(parts), r["reserveBefore"] + got["bridge"])

    def test_daily_floor_and_exact_period_resets(self):
        self.assertEqual(R0, 8_975_396 * 10**18)
        self.assertEqual(day_issuance(0), R0)
        value = R0
        for day in range(1, PERIOD_DAYS):
            value = value * 18_437_994_398_145_588_903 // 2**64
            self.assertEqual(day_issuance(day), value)
        for period in range(9):
            self.assertEqual(day_issuance(period * 1461), R0 // 2**period)
        self.assertGreater(day_issuance(11_687), TAIL)
        self.assertEqual(day_issuance(11_688), 35_060_140_625_000_000_000_000)
        self.assertEqual(day_issuance(2**32 - 1), TAIL)

    def test_full_issuance_path_clips_the_last_day(self):
        self.assertEqual(issued_before(0), 0)
        self.assertEqual(issued_before(1), R0)
        self.assertEqual(issued_before(TAIL_FROM_DAY + 9) - issued_before(TAIL_FROM_DAY), 9 * TAIL)
        last = 200 * 1461 // 4
        left = SUPPLY_CAP - issued_before(last)
        self.assertLess(left, TAIL)
        self.assertEqual(split(last, issued_before(last), 0, 0, 0)["total"], left)
        self.assertEqual(issued_before(last + 1), SUPPLY_CAP)
        self.assertEqual(issued_before(2**32 - 1), SUPPLY_CAP)

    def test_reserve_clips_before_halving_and_voters_take_the_remainder(self):
        self.assertEqual(split(0, SUPPLY_CAP - 7, 4000, 0, 99),
                         {"bridge": 2, "proposer": 2, "voter": 3, "total": 7})
        self.assertEqual(split(0, SUPPLY_CAP - 7, BPS, 8, 9),
                         {"bridge": 1, "proposer": 3, "voter": 3, "total": 7})
        self.assertEqual(split(1, 0, 0, 0, SUPPLY_CAP)["bridge"], 0)
        self.assertEqual(split(0, 0, BPS, 0, SUPPLY_CAP)["bridge"], R0)

    def test_no_extra_issue_when_reserve_is_full_or_supply_exhausted(self):
        for issued in (0, SUPPLY_CAP - 5, SUPPLY_CAP, SUPPLY_CAP + 1):
            for held in (0, 1, 9, 10, 11):
                row = split(0, issued, 5000, held, 10)
                self.assertEqual(row["total"], min(R0, max(0, SUPPLY_CAP - issued)))
                self.assertLessEqual(row["bridge"], max(0, 10 - held))
                self.assertEqual(row["bridge"] + row["proposer"] + row["voter"], row["total"])

    def test_price_units_and_minimum_share(self):
        # One ETH of gas plus a dedicated hour, each coin priced at one USD.
        args = dict(gas=10**9, gas_price_wei=10**9, eth_usd_e6=10**6,
                    native_usd_e6=10**6, seconds=3600, margin_bps=0)
        row = scenario(0, **args)
        self.assertEqual(row["costUsdE6PerDelivery"], 6_542_000)
        self.assertEqual(row["requiredPerDelivery"], 6542 * UNIT // 1000)
        self.assertEqual(row["requiredDaily"], 39_252 * UNIT // 1000)
        self.assertEqual(row["requiredBpsBeforeReserveLimit"], 1)
        self.assertEqual(row["fullDeliveriesFromNewIssue"], 6)
        self.assertEqual(scenario(0, **args, bps=0)["fullDeliveriesFromNewIssue"], 0)
        self.assertEqual(scenario(0, **args, held=1, limit=row["requiredDaily"])["fullDeliveriesFromNewIssue"], 5)
        self.assertEqual(scenario(0, **dict(args, margin_bps=2500))["requiredDaily"],
                         row["requiredDaily"] * 5 // 4)

    def test_rounding_preserves_sub_microdollar_precision(self):
        row = scenario(0, gas=1, seconds=1, gas_price_wei=1, eth_usd_e6=10**6,
                       native_usd_e6=10**6, margin_bps=0)
        self.assertEqual(row["billedSeconds"], 60)
        self.assertEqual(row["gasWeiPerDelivery"], 1)
        self.assertEqual(row["requiredPerDelivery"], (5542 * UNIT + 59999) // 60000 + 1)

    def test_insufficient_issuance_and_throughput_are_distinct(self):
        row = scenario(0, gas=1, seconds=14401, issued=SUPPLY_CAP - 1)
        self.assertGreater(row["requiredBpsBeforeReserveLimit"], BPS)
        self.assertEqual(row["selectedBps"], BPS)
        self.assertEqual(row["shortfallFromNewIssue"], row["requiredDaily"] - 1)
        self.assertFalse(row["fitsOneSerialWorker"])
        exhausted = scenario(0, gas=1, seconds=14400, issued=SUPPLY_CAP)
        self.assertIsNone(exhausted["requiredBpsBeforeReserveLimit"])
        self.assertEqual(exhausted["fullDeliveriesFromNewIssue"], 0)
        self.assertTrue(exhausted["fitsOneSerialWorker"])

    def test_reject_invalid_amounts_and_non_integer_inputs(self):
        for i, bad in ((0, -1), (0, 2**32), (1, -1), (1, 2**128), (2, -1), (2, 10001),
                       (3, True), (3, -1), (4, -1), (4, 0.5)):
            args = [0, 0, 10, 0, SUPPLY_CAP]
            args[i] = bad
            with self.subTest(i=i, bad=bad), self.assertRaises(ValueError):
                split(*args)
        for opts in ({"gas": 0}, {"seconds": -1}, {"native_usd_e6": 0}, {"eth_usd_e6": 0},
                     {"gas_price_wei": -1}, {"margin_bps": True}):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                scenario(0, **({"gas": 1} | opts))
