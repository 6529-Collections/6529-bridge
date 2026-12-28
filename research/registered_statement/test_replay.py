"""Fixture-independent checks on the replay harness. The real proof runs in replay.py."""

import subprocess
import unittest
from pathlib import Path

from . import replay


class TestReplay(unittest.TestCase):
    def test_wrong_checker_stops_before_build(self):
        here = Path(__file__).resolve()
        with self.assertRaisesRegex(ValueError, "unexpected digest"):
            replay.replay(here.parent, here, replay.ROOT)

    def test_output_must_be_new_and_external(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            replay.fresh(replay.ROOT)
        with self.assertRaises(FileExistsError):
            replay.fresh(replay.ROOT.parent)

    def test_process_error_is_not_proof_refusal(self):
        for rc, stdout, stderr in [
            (2, b"", b"proof refused"),
            (1, b"unexpected readout", b"proof refused"),
            (1, b"", b""),
            (1, b"", b"invalid public field"),
        ]:
            with self.subTest(status=rc, stdout=stdout, stderr=stderr):
                result = subprocess.CompletedProcess([], rc, stdout, stderr)
                with self.assertRaises(ValueError):
                    replay.check_reader_result(result, False)

    def test_public_error_and_execution_error_are_distinct(self):
        public = subprocess.CompletedProcess([], 1, b"", b"wrong schedule\n")
        self.assertEqual(replay.check_reader_result(public, None), "wrong schedule")
        proof = subprocess.CompletedProcess([], 1, b"", b"proof refused\n")
        self.assertEqual(replay.check_reader_result(proof, False), "proof refused")

    def test_receipt_and_readout_are_bound(self):
        result = {
            "priorChecks": [],
            "meter": [{"gas": 360542, "txid": "first"}],
            "nic": "36",
        }
        digest = replay.result_digest(result)
        result["meter"][0]["txid"] = "second"
        self.assertEqual(replay.result_digest(result), digest)
        self.assertEqual(result["meter"][0]["txid"], "second")
        result["meter"][0]["gas"] += 1
        self.assertNotEqual(replay.result_digest(result), digest)
        result["meter"][0]["gas"] -= 1
        result["nic"] = "37"
        self.assertNotEqual(replay.result_digest(result), digest)
