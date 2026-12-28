"""Run with a local Anvil. Draft single-signature checks confer no authority."""

from unittest import TestCase

from .block_readings_test import TDH_PIN
from .daily_cost import chain
from .draft_verifier import DraftVerifier
from .validator_window import duty
from .block_readings import inputs


class DraftTest(TestCase):
    def test_native_statement_and_different_seat_or_checkpoint(self):
        start, rows = inputs("tdh", TDH_PIN)
        keys, signature = start[6], rows[0][1][-1][:2264]
        _, msg = duty(start, start[1], 0, rows[0][1][0])
        _, later = duty(start, rows[0][0].root, 1, rows[1][1][0])
        with chain() as rpc:
            verifier = DraftVerifier(rpc)
            self.assertTrue(verifier.verify(keys[0], msg, signature))
            self.assertFalse(verifier.verify(keys[1], msg, signature))
            self.assertFalse(verifier.verify(keys[0], later, signature))
            self.assertEqual(verifier.accepted, 1)
