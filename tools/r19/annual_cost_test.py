"""Direct checkpoint timing, recovery and duty sizes."""
from unittest import TestCase

from .annual_cost import CROSS, SAME, duties, opportunities, recovery


class ProjectionTests(TestCase):
    def test_opportunities_and_daily_crossing(self):
        for interval, n in [(15, 34), (30, 34), (60, 23), (240, 6), (1440, 1)]:
            timeline = list(opportunities(interval))
            self.assertEqual(len(timeline), n)
            self.assertEqual(sum(gap for gap, _ in timeline), 36)
            self.assertEqual(timeline[-1][1], CROSS)
            self.assertTrue(all(cost == SAME for _, cost in timeline[:-1]))

    def test_no_prefix_discount(self):
        self.assertEqual(recovery(1)["replay_gas"], 186_905_336)
        self.assertEqual(recovery(365)["replay_gas"], 68_220_447_592)
        self.assertEqual(recovery(30)["repeated_day_gas"], 246_302_910)
        self.assertEqual(recovery(365)["repeated_day_bytes"], 14_417_500)

    def test_bad_inputs(self):
        with self.assertRaises(ValueError):
            recovery(False)
        with self.assertRaises(ValueError):
            list(opportunities(17))

    def test_prospective_votes_do_not_fit(self):
        for keys, peak in ((1000, 125), (2000, 250), (4096, 512), (13796, 1725)):
            costs = duties(keys)
            self.assertEqual(costs["peak_voters"], peak)
            self.assertLessEqual(costs["bls_peak_vote_item_bytes"], 6144)
            self.assertEqual(costs["shs_epoch_signatures_bytes"], 2264 * keys)
            self.assertGreater(costs["shs_peak_signatures_bytes"], 16384)
            self.assertGreater(costs["shs_raw_signature_zero_floor"], 2**24)
        with self.assertRaises(ValueError):
            duties(65536)
