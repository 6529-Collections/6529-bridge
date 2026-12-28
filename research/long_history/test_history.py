"""Small, offline tests. No fixture signing or presence of an archive is required."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import audit, run
from .build import HERE, STOCK_VALIDATOR


class Boundaries(unittest.TestCase):
    def test_fixed_inputs(self):
        path = HERE / "anchor.json"
        self.assertEqual(audit.digest(path), audit.ANCHOR)
        anchor = audit.load(path)
        self.assertEqual(anchor["bootstrapSha256"], audit.BOOT)
        self.assertEqual((anchor["name"], anchor["slotMs"], anchor["dayCount"]), ("long6529a", 300000, 367))
        self.assertEqual(STOCK_VALIDATOR, "756669ad3bce2bfc89af45da0f9fca295fac6674")
        generator = (HERE / "generate.rs").read_text(encoding="utf-8")
        for selected, (history, leaves, records, stable) in audit.PINS.items():
            self.assertIn(f'"{selected}"', generator)
            self.assertIn(history, generator)
            for pin in (history, leaves, records, stable):
                self.assertEqual(len(bytes.fromhex(pin)), 32)

    def test_explicit_flag(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            run.arguments(["--snapshot", "month", "--validator", ".", "--reference", ".", "--output", "."])

    def test_every_day_keeps_the_initial_six(self):
        wallets = [f"0x{i:040x}" for i in range(6)]
        entries = [dict(account=f"0x{i:064x}", keyId=i, weight=1, active=True) for i in range(6)]
        days = [dict(day=audit.FIRST + i, root=i, entries=entries, w=6, x=6, f=0) for i in range(2)]
        audit.check_rosters(days, wallets, 2)
        with self.assertRaisesRegex(ValueError, "roster days"):
            audit.check_rosters(days[:1], wallets, 2)
        days[1]["entries"] = [*entries[:-1], dict(entries[-1], active=False)]
        with self.assertRaisesRegex(ValueError, "daily roster"):
            audit.check_rosters(days, wallets, 2)
        days[1]["entries"] = [*entries[:-1], dict(entries[-1], keyId=10)]
        with self.assertRaisesRegex(ValueError, "daily roster"):
            audit.check_rosters(days, wallets, 2)

    def test_fresh_directory_and_pinned_history_required_before_build(self):
        with tempfile.TemporaryDirectory() as scratch, patch.object(run, "build") as build:
            directory = Path(scratch)
            reference = directory / "blocks.bin"
            reference.write_bytes(b"an incomplete archive")
            args = run.arguments(["--synthetic-long6529a", "--snapshot", "month", "--validator", scratch,
                                  "--reference", str(reference), "--output", scratch])
            with self.assertRaisesRegex(ValueError, "fresh output"):
                run.run(args)
            args.output = directory / "new"
            with self.assertRaisesRegex(ValueError, "wrong archived"):
                run.run(args)
            self.assertFalse(args.output.exists())
            build.assert_not_called()

    def test_comparison_omits_only_timings(self):
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            f = folder / "tip.json"
            tip = dict(elapsedMs=10, peakWorkingSetBytes=None, height=audit.HEIGHT["month"])
            f.write_text(json.dumps(tip), encoding="utf-8")
            original = audit.inventory(folder)
            tip.update(elapsedMs=20, peakWorkingSetBytes=123)
            f.write_text(json.dumps(tip), encoding="utf-8")
            self.assertEqual(audit.inventory(folder), original)
            tip.update(height=0)
            f.write_text(json.dumps(tip), encoding="utf-8")
            self.assertNotEqual(audit.inventory(folder), original)
            tip.update(height=audit.HEIGHT["month"])
            f.write_text(json.dumps(tip), encoding="utf-8")
            (folder / "openings").mkdir()
            (folder / "openings" / "4.json").write_bytes(b"{}")
            self.assertNotEqual(audit.inventory(folder), original)


if __name__ == "__main__":
    unittest.main()
