"""Fast offline checks. The signed-path drills require the external archive."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools.r19 import compact
from tools.r19.recovery_cost import RATE

from .__main__ import run
from .archive import HORIZONS, PINS, Sparse, bootstrap
from .build import PIN, ROOT, replace
from .evidence import compare, receipts
from .meter import CEILING, RUNTIME
from .run import epochs


class LongLinkTests(unittest.TestCase):
    def test_year_publication_limits(self):
        result = compact.read(Path(__file__).with_name("year.json"))
        self.assertEqual(result["bootstrap"], PIN)
        fields = (
            "signedThrough",
            "historySha256",
            "leavesSha256",
            "rostersSha256",
            "recordsSha256",
        )
        self.assertEqual(tuple(result[k] for k in fields), PINS["year"])
        for days, case in zip(HORIZONS["year"], result["cases"], strict=True):
            with self.subTest(days=days):
                self.assertEqual(case["days"], days)
                self.assertEqual(case["height"], 288 * days)
                self.assertEqual(case["throughSlot"], 288 * days + 24)
                self.assertEqual(case["counts"], [[5, 6, 6, 0]])
                self.assertEqual(case["rule"], 18)
                self.assertEqual(case["publications"], 1)
                self.assertEqual(case["prepared"], days)
                loop, marker = case["loop"], case["marker"]
                self.assertEqual(loop["terminalLimit"], CEILING)
                self.assertGreater(loop["finalGas"], RATE)
                self.assertLessEqual(loop["refusedProbe"]["gas"], RATE)
                self.assertEqual(marker["terminalLimit"], RATE)
                self.assertIsNone(marker["refusedProbe"])
                self.assertEqual(loop["refusedProbe"]["tx"], marker["terminalTx"])
                self.assertNotEqual(
                    loop["refusedProbe"]["receiptSha256"],
                    marker["terminalReceiptSha256"],
                )
                self.assertEqual(loop["bytes"], marker["bytes"])
                self.assertEqual(loop["duplicateGas"], marker["duplicateGas"])
                self.assertEqual(
                    loop["gas"] - loop["finalGas"], marker["gas"] - marker["finalGas"]
                )
                for mode, runtime in RUNTIME.items():
                    deployed = result["deployments"][mode]
                    self.assertEqual(
                        deployed["contracts"]["meter"]["runtimeHash"], runtime
                    )
                    row = case[mode]
                    self.assertEqual(row["restartAfter"], days // 2)
                    self.assertEqual(row["count"], days + 1)
                    self.assertLessEqual(row["maxGas"], row["terminalLimit"])
                    self.assertEqual(
                        row["receipts"]["count"], 2 + 2 * (days + 1) + (mode == "loop")
                    )

    def test_calendar_spans_authentication_and_endpoint(self):
        for count in (1, 7, 30, 31, 365, 366):
            route = epochs(count)
            self.assertEqual(len(route), count + 1)
            self.assertEqual(route[-1] * 8, count * 288)
            for i, epoch in enumerate(route[:-1]):
                self.assertEqual(epoch * 8, 288 * i + 264)
                self.assertEqual((epoch + 3) * 8, 288 * (i + 1))
            self.assertLess((route[-1] + 3) * 8, 367 * 288)

    def test_sparse_index_has_identical_odd_carries(self):
        regular = compact.Builder.__new__(compact.Builder)
        sparse = Sparse.__new__(Sparse)
        for index in (regular, sparse):
            index.levels = []
            index.count = 0
        leaves = [compact.word(i + 1) for i in range(129)]
        regular.row = lambda h: leaves[h - 1]
        sparse.leaves = b"".join(leaves)
        with patch.object(compact, "leaf", side_effect=lambda row: row):
            for size in (1, 3, 9, 10, 31, 63, 64, 65, 128, 129):
                regular.extend(size)
                sparse.extend(size)
                self.assertEqual(regular.levels, sparse.levels)

    def test_refuses_changed_anchor_and_reused_work(self):
        with TemporaryDirectory() as td:
            path = Path(td)
            (path / "anchor.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "changed start"):
                bootstrap(path)
            for work in (path, ROOT / "do-not-create"):
                with self.assertRaisesRegex(ValueError, "outside the checkout"):
                    run(work, path, {})

    def test_patch_requires_exactly_one_match(self):
        for text in ("", "a a"):
            with self.assertRaisesRegex(ValueError, "unexpected prototype"):
                replace(text, "a", "b")

    def test_receipt_index_detects_gap_or_replay(self):
        first = {"number": 1, "receiptSha256": "a" * 64}
        for i in (1, 3):
            with self.assertRaisesRegex(ValueError, "missing receipt"):
                receipts([first, dict(first, number=i)])

    def test_comparison_requires_identical_evidence(self):
        common = {
            k: None
            for k in (
                "end",
                "root",
                "state",
                "daysPrepared",
                "bytes",
                "scope",
                "duplicateGas",
            )
        }
        with self.assertRaisesRegex(ValueError, "evidence divergence"):
            compare(
                dict(common, receipts=[{}, {}, {"calldata": "0x01"}]),
                dict(common, receipts=[{}, {}, {"calldata": "0x02"}]),
            )
