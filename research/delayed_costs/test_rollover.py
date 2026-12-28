"""Timing and payment boundary checks for the rollover report."""

from unittest import TestCase

from .model import Terms
from .rollover import economics, lag, phase, report, split, stale
from .routes import compare
from .test_model import row


def example(epoch, slot, elapsed=111, **args):
    return dict(row(epoch), observedSlot=slot, required=False,
                clocks=dict(captured=500 + slot, build=501 + slot, ready=502 + slot,
                            receiptChecked=500 + slot + elapsed), **args)


class Rollover(TestCase):
    def test_later_preparation_cost_and_time(self):
        prior = [example(320, 2600), example(324, 2632)]
        early = example(331, 2688, authorizes=20747, lossGas=1520850)
        early.update(gas=9520195, supportSlot=2688)
        late = example(350, 2840, authorizes=20747, lossGas=962060)
        late.update(gas=5228375, supportSlot=2840)
        next_day = example(362, 2920, lossGas=1077300)
        next_day.update(gas=6917074, supportSlot=2920)
        options = ([331, 335, 339, 346, 350, 354], Terms(), 92512, [5*10**9], [1], [3600])
        a = compare(prior + [early, next_day], *options)
        b = compare(prior + [late, next_day], *options)
        self.assertEqual(a["remaining_after_finality_s"], 4699)
        self.assertEqual(b["remaining_after_finality_s"], 139)
        self.assertEqual(b["later_prepared_epochs"], [354])
        self.assertEqual(a["cases"][0]["combined_short_wei"], 6120085000000000)
        self.assertEqual(b["cases"][0]["combined_short_wei"], 0)
        self.assertEqual(b["previous_age_s"], 7501)

    def test_capture_not_same_as_initial_support(self):
        rows = [example(2, 100), example(9, 102), example(10, 106)]
        old, new = split(rows, 100)
        self.assertEqual(old, rows[:2])
        self.assertEqual(new, rows[2:])
        self.assertEqual(report(old)["support_to_capture_s"]["max"], 1800)
        with self.assertRaises(ValueError):
            split(rows[::-1], 100)
        with self.assertRaises(ValueError):
            lag(example(10, 106, 1))

    def test_cross_day_stale_interval_and_reserve(self):
        rows = [example(354, 2873, 192), example(362, 2920)]
        a = stale(rows, 2873*30000, 2928*30000, Terms(), 1800)
        self.assertEqual(a["gaps"][0]["stale_ms"], 900111)
        self.assertEqual(a["longest_gap_ms"], 900111)
        self.assertEqual(stale(rows, 2873*30000, 2928*30000, Terms(), 2700)["gaps"][0]["stale_ms"], 111)
        self.assertFalse(stale(rows, 2873*30000, 2928*30000, Terms(application_s=0), 2700)["gaps"])

    def test_one_second_over_and_exact_deadline(self):
        current, prior = example(303, 2473), example(299, 2440)
        late = phase(current, prior, Terms(), 10**9, 1, 92512)
        self.assertEqual(late["expires_in_s"], -1)
        self.assertEqual(late["max_credit_wei"], 0)
        last = phase(current, prior, Terms(inclusion_s=47), 10**9, 1, 92512)
        self.assertEqual(last["expires_in_s"], 0)
        self.assertGreater(last["credit_wei"], 0)

    def test_prior_voluntary_update_reduces_authorization_offer(self):
        current = example(331, 2688, authorizes=20747)
        current.update(required=True, gas=9_520_213, size=49_476, nonzero=33_502)
        earlier, later = example(324, 2632), example(328, 2664)
        a = phase(current, earlier, Terms(), 5*10**9, 0, 92512)
        b = phase(current, later, Terms(), 5*10**9, 0, 92512)
        self.assertEqual(a["deficit_wei"], 0)
        self.assertGreater(b["required_wei"], b["max_credit_wei"])
        self.assertEqual(b["required_wei"], 48415925000000000)
        race = phase(current, later, Terms(), 5*10**9, 1, 92512)
        self.assertEqual(race["required_wei"], 56120025000000000)
        self.assertEqual(race["deadline_max_price_wei"], 3499044692)
        comparison = economics([later, current], earlier, Terms(), 5*10**9, 1, 92512, [3600], 0, 90000)
        self.assertEqual(comparison["user_wei"] + comparison["routine_wei"], comparison["available_wei"])
        self.assertEqual(comparison["short"], 1)
