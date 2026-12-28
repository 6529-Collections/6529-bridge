"""Application receipts and verified historical NIC remain separate."""

from dataclasses import replace
from unittest import TestCase

from .sepolia_pilot import join, state, transactions


class PilotTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.header, cls.readings = state.verified()
        cls.anchor, cls.receipts = transactions.verified()

    def test_publication_age_and_historical_results(self):
        self.assertEqual(self.header, self.anchor)
        report = join(self.header, self.readings, self.receipts)
        self.assertEqual((report["transactions"], report["gas"], report["fee_wei"]),
                         (16, 138226338, 74412545583186))
        self.assertTrue(report["expired"])
        first, late, last = report["scores"]
        self.assertEqual(first["publication"]["age_s"], 112)
        self.assertEqual(late["age_at_acceptance_s"], 184)
        self.assertIsNone(late["publication"])
        self.assertEqual((last["publication"]["age_s"], last["publication"]["remaining_s"]), (164, 16))

    def test_a_receipt_from_a_different_record_cannot_match(self):
        first, late, last = self.readings
        for field in (dict(accepted=last.accepted + 1), dict(height=first.height),
                      dict(rating=late.rating), dict(scheduled=last.scheduled - 17)):
            changed = replace(last, **field)
            with self.assertRaises(ValueError):
                join(self.header, (first, late, changed), self.receipts)
        for receipts in (self.receipts[:-1], self.receipts + self.receipts[-1:]):
            with self.assertRaises(ValueError):
                join(self.header, self.readings, receipts)
