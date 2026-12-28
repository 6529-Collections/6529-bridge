"""Offline controls for the historical consumer and endpoint selector."""

from unittest import TestCase
from unittest.mock import Mock

from .__main__ import extend_routes
from .evm import IDENTITY, history_proof, policy
from .inputs import fingerprint
from .verify import stable


class TestPolicy(TestCase):
    def setUp(self):
        self.fact = (92, 729, 1_000, 1, True, b"record")

    def test_exact_epoch_not_block_epoch(self):
        self.assertTrue(policy(self.fact, 92, 1_300, 300))
        self.assertFalse(policy(self.fact, 91, 1_300, 300))

    def test_not_yet_observed_or_already_stale(self):
        self.assertFalse(policy(self.fact, 92, 999, 300))
        self.assertFalse(policy(self.fact, 92, 1_301, 300))

    def test_authenticated_absence_does_not_grant_presence(self):
        absent = self.fact[:4] + (False, b"")
        self.assertFalse(policy(absent, 92, 1_000, 0))


class TestHistory(TestCase):
    def test_identity_only_at_exact_endpoint(self):
        builder = Mock()
        self.assertEqual(history_proof(builder, 825, 825), IDENTITY)
        self.assertEqual(IDENTITY, bytes.fromhex("0100"))
        builder.history.assert_not_called()

    def test_earlier_observer_needs_ancestry(self):
        builder = Mock()
        self.assertIs(history_proof(builder, 730, 825), builder.history.return_value)
        builder.history.assert_called_once_with(730, 825)

    def test_later_observer_is_unavailable(self):
        builder = Mock()
        with self.assertRaisesRegex(ValueError, "observer beyond"):
            history_proof(builder, 832, 825)
        builder.history.assert_not_called()


class TestFollowup(TestCase):
    def test_first_later_endpoint_and_skipped_boundary(self):
        builder = Mock()
        builder.plan.side_effect = [
            ({"height": 832}, None, [{"height": 858}], None, 5),
            ValueError("skipped selected start"),
            ({"height": 850}, None, [{"height": 882}], None, 5),
        ]
        routes = {107: (825, 850)}
        extend_routes(builder, routes, [107, 108, 110, 111, 112], 850)
        self.assertEqual(routes, {107: (825, 850), 108: (832, 858), 111: (850, 882)})
        self.assertEqual(builder.plan.call_count, 3)

    def test_incomplete_extension(self):
        builder = Mock()
        builder.plan.return_value = ({"height": 832}, None, [{"height": 858}], None, 5)
        with self.assertRaisesRegex(ValueError, "does not cover"):
            extend_routes(builder, {107: (825, 850)}, [107, 108], 850)

    def test_unavailable_data_is_not_a_coverage_decision(self):
        builder = Mock()
        builder.plan.side_effect = ValueError("missing boundary")
        with self.assertRaisesRegex(ValueError, "missing boundary"):
            extend_routes(builder, {107: (825, 850)}, [108], 850)

    def test_elapsed_time_does_not_pin_a_local_receipt(self):
        receipt = {"gas": 123, "calldata": "0x01", "submitMs": 22, "tx": "0x02", "block": "0x03"}
        expected = fingerprint(stable([receipt]))
        same = dict(receipt, submitMs=7, tx="0x04", block="0x05")
        self.assertEqual(fingerprint(stable([same])), expected)
        self.assertNotEqual(fingerprint(stable([dict(same, gas=122)])), expected)
        self.assertNotEqual(fingerprint(stable([dict(same, calldata="0x06")])), expected)
