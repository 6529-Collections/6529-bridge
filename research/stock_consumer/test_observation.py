"""Read the closed experiment without touching an RPC or mutating any report."""

import os
import unittest
from copy import deepcopy
from pathlib import Path

from reader.codec import parse
from research.stock_refresh.replay import unpack
from research.stock_warm.replay import inputs

from .__main__ import OBSERVATIONS, evidence_digest, pinned
from .application import verify

PIN = "7c997e2796047938bbabb32a0acb78dbb39c558deda16662f5e7c50be50eeb75"


@unittest.skipUnless(os.getenv("WALLET_EVIDENCE_ROOT"), "needs a sealed rehearsal")
class ObservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(os.environ["WALLET_EVIDENCE_ROOT"])
        cls.folder = root / "stock-retarget-inputs"
        pinned(cls.folder, PIN)
        raw = (root / "stock-consumer/run03/result.json").read_bytes()
        cls.cases = parse(raw)["branches"]
        _, offers, _ = inputs(
            root / "stock-warm/reviewplan", root / "stock-tail/review01", cls.folder
        )
        cls.rows = {
            int(path.name): unpack(path, "advance.bin", offer)[1]
            for path, offer in offers
        }

    def test_all_reads_match(self):
        self.assertEqual(len(self.cases), 12)
        self.assertEqual(evidence_digest(self.cases), OBSERVATIONS)
        for case in self.cases:
            verify(
                self.folder,
                case["observed"],
                case["transactions"][0],
                self.rows[case["support"]],
            )

    def test_evidence_is_ordered_and_binds_metered_receipts(self):
        self.assertNotEqual(evidence_digest(self.cases[::-1]), OBSERVATIONS)
        for key in ("gas", "block", "tx", "status", "expected"):
            replacement = deepcopy(self.cases)
            cost = replacement[1]["observed"]["calls"]["unusedProof"]
            cost[key] = 123 if isinstance(cost[key], int) else "0x" + "ab" * 32
            self.assertNotEqual(evidence_digest(replacement), OBSERVATIONS)

    def test_changed_readout_refused_without_checksum(self):
        case = self.cases[0]
        tx = case["transactions"][0]
        row = self.rows[case["support"]]
        for path, value in [
            ("wallet.walletTDH", 2),
            ("wallet.gasEstimate", 1),
            ("binding.nic", 0),
            ("policy.checked.allowed", True),
            ("policy.finality.cycleLag", 0),
            ("calls.binding.call_sha256", "00" * 32),
            ("calls.unusedProof.status", 1),
            ("calls.wrongRoot.expected", "0x00000000"),
            ("calls.tdh.gas", 90000),
            ("replayed.sender", "0x" + "00" * 20),
        ]:
            changed = deepcopy(case["observed"])
            dest = changed
            *parents, key = path.split(".")
            for part in parents:
                dest = dest[part]
            self.assertNotEqual(dest[key], value)
            dest[key] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify(self.folder, changed, tx, row)
        with self.assertRaises(ValueError):
            verify(self.folder, self.cases[-1]["observed"], tx, row)

    def test_require_manifest(self):
        with self.assertRaises(ValueError):
            pinned(self.folder, "00" * 32)
