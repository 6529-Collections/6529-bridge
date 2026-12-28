"""Integer accounting tests on synthetic jobs only."""

from dataclasses import replace
from unittest import TestCase

from .prover_economics import Offer, Policy, Standby, Supplier, scenarios, simulate


class EconomicsTest(TestCase):
    policy = Policy(100, 10, 4, 10, 2, 3, 20)
    supplier = Supplier("A", 1, 2, 8)
    backup = Supplier("B", 2, 3, 5)
    standby = Standby("B", retainer=5, activation_time=2)
    job = Offer("daily", 4, 6, 5)

    def test_cost_and_recovery_round_up(self):
        result = simulate(self.policy, [self.supplier], [self.job])
        self.assertEqual(result["proof_credits"], 10)
        self.assertEqual(result["publication_cost"], 20)
        self.assertEqual(result["remaining"], 70)
        self.assertEqual(result["supplier_net"], {"A": 7})
        self.assertEqual(result["sponsor_recovery_per_read"], 8)

    def test_canonical_job_paid_once_with_competition(self):
        second = replace(self.supplier, name="B", proof_time=7)
        result = simulate(self.policy, [self.supplier, second],
                          [self.job, replace(self.job, reads=12, gas_price=1)])
        self.assertEqual(result["jobs"][0]["payee"], "B")
        self.assertEqual(result["jobs"][1]["status"], "duplicate")
        self.assertEqual(result["fresh_reads"], 4)
        self.assertEqual(result["remaining"], 70)
        self.assertEqual(result["supplier_net"], {"A": -3, "B": 7})
        self.assertEqual(result["uncovered_supplier_cost"], 3)

    def test_both_caps_apply_before_work_and_exact_budget_is_allowed(self):
        result = simulate(replace(self.policy, period_budget=50), [self.supplier], [
            replace(self.job, gas_price=11), replace(self.job, job="2", gas_price=10),
            replace(self.job, job="3"),
        ])
        self.assertEqual([j["status"] for j in result["jobs"]], ["gas_cap", "fresh", "unfunded"])
        self.assertEqual(result["remaining"], 0)
        self.assertEqual(result["supplier_net"], {"A": 7})

    def test_expiry_boundaries_and_costs(self):
        result = simulate(self.policy, [self.supplier], [
            replace(self.job, source_age=7), replace(self.job, job="2", source_age=10),
        ])
        self.assertEqual([j["status"] for j in result["jobs"]], ["expired_at_finality", "withheld"])
        self.assertEqual(result["remaining"], 70)
        self.assertEqual(result["supplier_net"], {"A": 5})
        self.assertIsNone(result["sponsor_recovery_per_read"])

    def test_no_suppliers_or_jobs(self):
        empty = simulate(self.policy, [], [self.job])
        self.assertEqual(empty["jobs"][0]["status"], "no_supply")
        self.assertEqual(empty["remaining"], 100)
        self.assertEqual(simulate(self.policy, [self.supplier], [])["supplier_net"], {"A": -1})

    def test_reserve_standby_and_charge_rehearsal_once(self):
        pair = [self.supplier, self.backup]
        result = simulate(replace(self.policy, period_budget=34), pair, [self.job], standby=self.standby)
        self.assertEqual(result["jobs"][0]["status"], "unfunded")
        self.assertEqual(result["remaining"], 29)
        self.assertEqual(result["supplier_net"], {"A": -1, "B": 0})
        with self.assertRaises(ValueError):
            simulate(replace(self.policy, period_budget=4), pair, [], standby=self.standby)

    def test_backup_only_activates_on_scheduled_outage(self):
        jobs = [
            self.job,
            replace(self.job, job="request", unavailable=("A",), request_budget=30),
            replace(self.job, job="outage", unavailable=("A",)),
            replace(self.job, job="offline", unavailable=("A", "B")),
        ]
        result = simulate(self.policy, [self.supplier, self.backup], jobs, standby=self.standby)
        daily, request, outage, offline = result["jobs"]
        self.assertEqual(daily["payee"], "A")  # B sits out even though faster
        self.assertEqual(request["status"], "no_supply")
        self.assertEqual(outage["payee"], "B")
        self.assertEqual(outage["final_age"], 18)
        self.assertEqual(offline["status"], "no_supply")
        self.assertEqual(result["supplier_net"], {"A": 7, "B": 7})
        self.assertEqual(result["remaining"], 35)

    def test_usable_fee_checks_action_window_and_releases_unused_reserve(self):
        policy = replace(self.policy, period_budget=50, use_time=1, pay_on_usable=True)
        second = replace(self.job, job="next", source_age=5)
        usable = simulate(policy, [self.supplier], [self.job, second])
        first, following = usable["jobs"]
        self.assertEqual(first["status"], "insufficient_time")
        self.assertNotIn("payee", first)
        self.assertEqual(first["spend"], 20)
        self.assertEqual(following["status"], "fresh")
        self.assertEqual(usable["remaining"], 0)
        self.assertEqual(usable["publication_cost"], 40)
        self.assertEqual(usable["proof_credits"], 10)
        inclusion = simulate(replace(policy, pay_on_usable=False), [self.supplier], [self.job, second])
        self.assertEqual(inclusion["jobs"][1]["status"], "unfunded")
        self.assertEqual(inclusion["fresh_reads"], 0)

    def test_requests_cannot_drain_daily_pool_or_inflate_read_recovery(self):
        jobs = [
            replace(self.job, request_budget=0),
            replace(self.job, job="small", request_budget=29),
            replace(self.job, job="extra", request_budget=30, reads=999),
            replace(self.job, job="extra", request_budget=30),
            self.job,
        ]
        result = simulate(replace(self.policy, period_budget=30), [self.supplier], jobs)
        self.assertEqual([j["status"] for j in result["jobs"]],
                         ["duplicate", "unfunded", "fresh", "duplicate", "fresh"])
        self.assertEqual(result["request_spend"], 30)
        self.assertEqual(result["sponsor_spend"], 30)
        self.assertEqual(result["scheduled_reads"], 4)
        self.assertEqual(result["fresh_reads"], 1003)
        self.assertEqual(result["sponsor_recovery_per_read"], 8)

    def test_bad_inputs(self):
        for bad in (-1, True, 0.1):
            with self.assertRaises(ValueError):
                simulate(self.policy, [self.supplier], [replace(self.job, reads=bad)])
        with self.assertRaises(ValueError):
            simulate(self.policy, [self.supplier] * 2, [self.job])
        with self.assertRaises(ValueError):
            simulate(self.policy, [self.supplier], [replace(self.job, unavailable=("typo",))])
        with self.assertRaises(ValueError):
            simulate(self.policy, [self.supplier], [replace(self.job, request_budget=-1)])
        with self.assertRaises(ValueError):
            simulate(replace(self.policy, pay_on_usable=1), [self.supplier], [self.job])

    def test_period_conservation_and_outage_tradeoff(self):
        runs = scenarios()
        for name, run in runs.items():
            with self.subTest(name=name):
                self.assertGreaterEqual(run["remaining"], 0)
                self.assertEqual(run["sponsor_spend"] + run["request_spend"],
                                 run["standby_credit"] + run["proof_credits"] + run["publication_cost"])
        self.assertEqual(runs["race_outage"]["fresh_reads"], 300)
        self.assertEqual(runs["standby_outage"]["fresh_reads"], 300)
        included = runs["standby_inclusion"]
        usable = runs["standby_usable"]
        self.assertEqual(included["fresh_reads"], 200)
        self.assertEqual(usable["fresh_reads"], 200)
        self.assertEqual(included["supplier_net"]["B"], 2_000_000)
        self.assertEqual(usable["supplier_net"]["B"], -2_000_000)
        self.assertEqual(included["remaining"], 0)
        self.assertEqual(usable["remaining"], 4_000_000)

    def test_examples(self):
        runs = scenarios()
        self.assertEqual(runs["single"]["sponsor_recovery_per_read"], 640_000)
        self.assertEqual(runs["race"]["supplier_net"], {"A": 5_000_000, "B": -7_000_000})
        self.assertEqual(runs["outage"]["fresh_reads"], 300)
        self.assertIsNone(runs["no_reads"]["sponsor_recovery_per_read"])
        self.assertEqual(runs["short_ttl"]["fresh_reads"], 0)
        self.assertEqual(runs["slow_proof"]["publication_cost"], 0)
        self.assertEqual(runs["high_gas_units"]["remaining"], 96_000_000)
        self.assertEqual(runs["price_spike"]["proof_credits"], 0)
