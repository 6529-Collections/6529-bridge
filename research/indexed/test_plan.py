"""Compare real pinned packet prefixes, including a previously skipped publication."""
import json
import unittest

from .plan import HERE, SLOT, START, plan


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.choice = json.loads((HERE / "choice.json").read_bytes())
        self.cached = json.loads((HERE / "cached.json").read_bytes())

    def test_skipping_only_when_the_intermediate_root_is_optional(self):
        jump = plan(self.choice, [288], [], [304], 9600)
        both = plan(self.choice, [288], [296], [304], 9600)
        self.assertEqual((jump["publish"], jump["gas"]), ([304], 5488694))
        self.assertEqual((both["publish"], both["gas"]), ([296, 304], 11811275))
        self.assertEqual([r["ageSeconds"] for r in both["answers"]], [9600, 7200])
        self.assertIsNone(plan(self.choice, [288], [296], [304], 9600, delay=1))

    def test_reuse_and_superseded_history(self):
        self.assertIsNone(plan(self.choice, [288, 304], [296], [], 99999))
        reused = plan(self.choice, [288, 304], [], [296, 304], 7200)
        self.assertEqual((reused["publish"], reused["gas"], len(reused["answers"])), ([], 0, 1))
        self.assertIsNone(plan(self.choice, [288, 304], [304], [], 7200, now=START + 328 * SLOT + 1))

    def test_full_prefix_selects_the_actual_price(self):
        self.assertEqual(plan(self.choice, [296], [304], [], 7200)["gas"], 5475385)
        self.assertEqual(plan(self.choice, [288, 296], [304], [], 7200)["gas"], 5476635)
        self.assertEqual(plan(self.cached, [296], [304], [], 7200)["gas"], 5451583)
        with self.assertRaisesRegex(ValueError, "unsupported"):
            plan(self.cached, [288], [], [304], 7200)

    def test_no_invented_gap_or_impossible_clock(self):
        self.assertIsNone(plan(self.choice, [], [320], [], 99999))
        self.assertIsNone(plan(self.choice, [], [], [304], 7199))
        for args in [([], [], 1000), ([-1], [], 999), ([], [304], 0)]:
            with self.assertRaises(ValueError):
                plan(self.choice, [], *args)

    def test_inconsistent_price_on_the_same_packet_stops_planning(self):
        self.choice["tests"]["both"]["steps"][0]["gas"] += 1
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            plan(self.choice, [288], [], [304], 9600)
