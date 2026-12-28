"""Synthetic receipt log for pricing only. No consensus or delivery authority."""

from copy import deepcopy
from unittest import TestCase

from .native_budget import BUDGET, DAY, GWEI, Payroll, bounty, measurements, simulate, study


def synthetic():
    rows = []

    def add(action, gas, **fields):
        rows.append(dict(action=action, tx=str(len(rows)), gas=gas, **fields))

    add("feed", 200)
    add("reader", 100)
    for i in range(1, 49):
        if i in (1, 25):
            add("roster", 50_000, day=i // 24)
        slot = i * 12
        add("relay", 7_000_000, first=slot - 11, height=slot, slot=slot,
            epoch=slot // 8 - 2 if slot >= 32 else 0)
    return dict(receipts=rows, gas=sum(r["gas"] for r in rows), relayGas=48 * 7_000_000,
                skipped=0, final=[70], heights=576)


class Budget(TestCase):
    def test_receipts_and_day_normalization(self):
        data = synthetic()
        _, result = measurements(data)
        self.assertEqual(result["deployments"], 300)
        self.assertEqual(result["gas_per_day"], 168_050_000)
        self.assertEqual(result["elapsed_s"], 2 * DAY)
        self.assertEqual(result["rosters"], 2)
        for field, invalid in (("tx", "0"), ("first", 2), ("gas", 1), ("slot", 1)):
            broken = deepcopy(data)
            broken["receipts"][3][field] = invalid
            with self.assertRaises(ValueError):
                measurements(broken)

    def test_premiums_and_caps(self):
        base = 11 * GWEI
        for elapsed, premium in [(0, 100_000), (599, 100_000), (600, 200_000),
                                 (3000, 3_200_000), (3600, 5_000_000), (DAY, 5_000_000)]:
            self.assertEqual(bounty("checkpoint", 10, 1, elapsed), base + premium * GWEI)
        self.assertEqual(bounty("execution", 10, 1, 300), base + 200_000 * GWEI)
        self.assertEqual(bounty("execution", 10, 1, DAY), base + 2_000_000 * GWEI)
        self.assertEqual(bounty("tdh", 10, 1, 19800), base + 15_000_000 * GWEI)
        self.assertEqual(bounty("tdh", 10, 1, DAY), base + 30_000_000 * GWEI)
        with self.assertRaises(ValueError):
            bounty("tdh", 10, 1, -1)

    def test_first_acceptance_and_bound_beneficiary(self):
        book = Payroll({"prover"})
        params = dict(at=12, payee="prover", submitter="stranger", price=42)
        self.assertEqual(book.accept(("checkpoint", 0), **params), 42)
        self.assertEqual(book.accept(("checkpoint", 0), **dict(params, submitter="next")), 0)
        self.assertEqual(book.credits, {"prover": 42})
        self.assertEqual(book.accept(("tdh", 0), **dict(params, payee="unknown")), 0)
        self.assertIn(("tdh", 0), book.closed)
        self.assertEqual(book.accept(("tdh", 0), **params), 0)
        self.assertEqual(book.credits, {"prover": 42})

    def test_rolling_budget_does_not_reset_at_midnight(self):
        book = Payroll({"prover"}, budget=20)
        kwargs = dict(payee="prover", submitter="open", price=20)
        book.accept("optional", at=DAY - 1, optional=True, **kwargs)
        self.assertFalse(book.room(DAY, 1))
        self.assertEqual(book.accept("floor", at=DAY, **kwargs), 20)
        self.assertFalse(book.room(2 * DAY - 2, 1))
        self.assertTrue(book.room(2 * DAY - 1, 20))
        self.assertEqual(book.peak, 20)

    def test_high_fees_floor_and_prefix_conservation(self):
        data = synthetic()
        result = study(data)["cases"]
        for name, case in result.items():
            with self.subTest(name=name):
                self.assertLessEqual(case["rolling_peak_wei"], BUDGET)
                self.assertEqual(case["checkpoint_floors"], 2)
                self.assertEqual(case["tdh_posts"], 2)
                self.assertEqual(case["total_wei"], case["optional_wei"] + case["floor_wei"] + case["tdh_wei"])
                self.assertEqual(case["delivered"] + case["backlog_blocks"] + case["trailing_blocks"], 576)
                if not name.startswith("compressed"):
                    self.assertEqual(case["quoted_gas"] + case["backlog_raw_gas"] + case["trailing_raw_gas"],
                                     data["gas"] - 300)
        high = result["raw_1000"]
        self.assertEqual(high["paid"], 2)
        self.assertGreater(high["floor_wei"], 2 * BUDGET)
        self.assertGreater(high["daily_with_backlog_wei"], high["daily_wei"])
        self.assertGreater(result["volunteer"]["posts"], result["volunteer"]["paid"])
        self.assertGreater(result["compressed_10"]["paid"], result["raw_10"]["paid"])

    def test_late_alternate_and_failed_hour(self):
        batches, _ = measurements(synthetic())
        ordinary = simulate(batches, 1)
        missed = simulate(batches, 1, missed={2})
        backup = simulate(batches, 1, missed={2}, standby=True)
        self.assertEqual(ordinary["events"][0]["hour"], 2)
        self.assertEqual(missed["events"][0]["start"], 1)
        self.assertGreater(missed["events"][0]["end"], ordinary["events"][0]["end"])
        self.assertEqual(missed["events"][0]["gas"], 28_050_000)
        self.assertEqual(backup["events"][0]["operator"], "B")
        self.assertGreater(backup["events"][0]["paid"], 0)
        self.assertEqual(backup["usable"], ordinary["usable"] - 1)
        self.assertEqual(backup["paid"], ordinary["paid"])
        for previous, following in zip(missed["events"], missed["events"][1:]):
            self.assertEqual(previous["end"] + 1, following["start"])

    def test_no_supply_cannot_satisfy_a_floor(self):
        batches, _ = measurements(synthetic())
        result = simulate(batches, 10, missed=range(48))
        self.assertEqual(result["checkpoint_floors"], 0)
        self.assertEqual(result["delivered"], 0)
        self.assertEqual(result["tdh_posts"], 2)
        self.assertEqual(result["backlog_blocks"], 564)
