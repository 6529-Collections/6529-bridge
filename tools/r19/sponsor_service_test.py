"""Offline schedule, eligibility and conservation tests."""

from dataclasses import replace
from unittest import TestCase

from .sponsor_service import Duty, Terms, US, scenarios, simulate


class Service(TestCase):
    terms = Terms(lifetime_s=15, gas=10, budget=100, source_s=2, spacing_s=10,
                  reserve_s=3, activate_s=4, gas_price=2, reward=5, attempt_cost=2)
    duty = Duty(number=1, delay_us=3 * US, primary_s=3, standby_s=1)

    def test_activation_requires_late_primary_and_cannot_double_pay(self):
        duties = [
            replace(self.duty, primary_s=4),  # Exactly at activation, no backup attempt.
            replace(self.duty, number=2, primary_s=5),  # Tie after both start.
            replace(self.duty, number=3, primary_s=6),
            replace(self.duty, number=4, primary_s=None),
        ]
        result = simulate(self.terms, duties)
        self.assertEqual([d["sender"] for d in result["duties"]],
                         ["primary", "primary", "standby", "standby"])
        self.assertEqual(result["total_gas"], 40)
        self.assertEqual(result["operator_net"], {"primary": 4, "standby": 4})
        self.assertEqual(result["remaining"], 0)
        with self.assertRaises(ValueError):
            simulate(self.terms, [self.duty, self.duty])

    def test_inclusive_reserve_boundary_and_unreimbursed_late_gas(self):
        duties = [replace(self.duty, delay_us=7 * US),
                  replace(self.duty, number=2, delay_us=7 * US + 1),
                  replace(self.duty, number=3, delay_us=10 * US + 1)]
        result = simulate(self.terms, duties)
        self.assertEqual(result["counts"], {"usable": 1, "insufficient_time": 1, "expired": 1})
        self.assertEqual(result["covered_us"], 0)
        self.assertEqual([d["credit"] for d in result["duties"]], [25, 0, 0])
        self.assertEqual(result["unreimbursed_gas_cost"], 40)
        self.assertEqual(result["operator_loss"], 41)
        self.assertEqual(result["spend_plus_loss_per_usable"], 66)

    def test_interval_union_clipped_to_cold_start_horizon(self):
        # Starts 8, 18, 28. Last permissible starts 22, 32, 42.
        # The horizon is [0, 30]. Two replacements cost three seconds
        # each when a read must remain current until the action finishes.
        result = simulate(replace(self.terms, lifetime_s=25),
                          [replace(self.duty, number=i) for i in range(1, 4)])
        self.assertEqual(result["covered_us"], 22 * US)
        self.assertEqual(result["current_us"], 16 * US)
        self.assertEqual(result["coverage_pct"], 73.333)

    def test_missing_publication_leaves_earlier_result_until_expiry(self):
        result = simulate(replace(self.terms, lifetime_s=25), [
            self.duty, Duty(2, 0, None, None), replace(self.duty, number=3)])
        self.assertEqual(result["counts"], {"usable": 1, "missing": 1, "blocked": 1})
        self.assertEqual(result["covered_us"], 14 * US)
        self.assertEqual(result["operator_net"], {"primary": 3, "standby": 0})

    def test_funds_held_until_failed_job_resolves(self):
        late = replace(self.duty, delay_us=8 * US)
        following = replace(self.duty, number=2)
        terms = replace(self.terms, budget=25)
        result = simulate(terms, [late, following])
        self.assertEqual(result["counts"], {"insufficient_time": 1, "unfunded": 1})
        self.assertEqual(result["remaining"], 25)
        self.assertIsNone(result["sponsor_per_usable"])
        self.assertEqual(result["operator_loss"], 22)
        # The first job settles exactly as the second reservation starts.
        later = simulate(replace(terms, spacing_s=13), [late, following])
        self.assertEqual(later["remaining"], 0)
        self.assertEqual(later["usable"], 1)

    def test_bad_inputs_and_unsupported_order(self):
        for bad in (replace(self.duty, delay_us=-1), replace(self.duty, primary_s=True),
                    replace(self.duty, standby_s=0.5), replace(self.duty, number=2)):
            with self.assertRaises(ValueError):
                simulate(self.terms, [bad])
        with self.assertRaises(ValueError):
            simulate(replace(self.terms, budget=-1), [self.duty])
        with self.assertRaisesRegex(ValueError, "ordered"):
            simulate(self.terms, [replace(self.duty, delay_us=15 * US),
                                  replace(self.duty, number=2, delay_us=0)])

    def test_guard_uses_a_quote_and_never_looks_at_future_polls(self):
        allowed = replace(self.terms, settlement_allowance_s=7)
        on_time = simulate(allowed, [self.duty])
        too_late = simulate(allowed, [replace(self.duty, delay_us=8 * US)])
        self.assertEqual((on_time["published"], too_late["published"]), (1, 1))
        self.assertEqual((on_time["usable"], too_late["usable"]), (1, 0))
        stopped = simulate(replace(allowed, settlement_allowance_s=8),
                           [replace(self.duty, delay_us=0), replace(self.duty, number=2)])
        self.assertEqual(stopped["counts"], {"withheld": 1, "blocked": 1})
        self.assertEqual(stopped["total_gas"], 0)
        self.assertEqual(stopped["operator_net"], {"primary": -2, "standby": 0})
        self.assertIsNone(stopped["roles"]["primary"]["reward_to_break_even"])
        self.assertEqual(stopped["remaining"], 100)

    def test_recorded_delays_and_local_costs(self):
        runs = scenarios()
        for name, run in runs.items():
            with self.subTest(name=name):
                budget = 50_000_000 if name == "capped" else 170_000_000
                self.assertEqual(len(run["duties"]), 120)
                self.assertEqual(sum(d["credit"] for d in run["duties"]), run["sponsor_spend"])
                self.assertEqual(run["remaining"] + run["sponsor_spend"], budget)
                self.assertLessEqual(run["peak_reserved"], budget)
                self.assertLessEqual(run["current_us"], run["covered_us"])
                self.assertLessEqual(run["covered_us"], run["horizon_us"])
                self.assertEqual(sum(r["wins"] for r in run["roles"].values()), run["usable"])
                self.assertEqual(sum(r["sent"] for r in run["roles"].values()), run["published"])
                for role, costs in run["roles"].items():
                    wins = costs["wins"]
                    cost = costs["at_risk_cost"]
                    self.assertEqual(run["operator_net"][role], wins * 100_000 - cost)
                    quoted = costs["reward_to_break_even"]
                    if wins:
                        self.assertLess((quoted - 1) * wins, cost)
                        self.assertGreaterEqual(quoted * wins, cost)
                    else:
                        self.assertIsNone(quoted)
        self.assertEqual(runs["pilot_control"]["usable"], 59)
        self.assertEqual(runs["short"]["usable"], 0)
        self.assertEqual(runs["source_23_slots"]["usable"], 59)
        self.assertEqual(runs["normal"]["usable"], 120)
        self.assertEqual(runs["normal"]["sponsor_per_usable"], 865_463)
        self.assertEqual(runs["amsterdam_floor"]["sponsor_per_usable"], 1_391_160)
        self.assertEqual(runs["slow"]["usable"], 109)
        self.assertEqual(runs["standby"]["usable"], 115)
        self.assertEqual(runs["standby"]["operator_net"]["standby"], -3_127_315)
        self.assertEqual(runs["standby"]["roles"]["standby"]["reward_to_break_even"], 264_596)
        self.assertEqual(runs["guarded_short"]["total_gas"], 0)
        self.assertEqual(runs["guarded_standby"]["usable"], 4)
        self.assertEqual(runs["guarded_standby"]["counts"]["blocked"], 115)
        self.assertEqual(runs["guarded_forty"]["usable"], 120)
        self.assertEqual(runs["guarded_forty"]["coverage_pct"], 97.285)
        self.assertEqual(runs["guarded_sixty_five"]["coverage_pct"], 99.321)
        self.assertEqual(runs["missing"]["counts"]["blocked"], 115)
        self.assertEqual(runs["capped"]["usable"], 57)
        self.assertEqual([runs[n]["coverage_pct"] for n in ("normal", "four_epochs", "two_epochs")],
                         [11.189, 22.348, 43.513])
