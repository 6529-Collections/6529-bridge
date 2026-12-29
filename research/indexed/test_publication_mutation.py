"""Self-tests for the terminal checkpoint mutation runner. No external node."""
import subprocess
import unittest
from contextlib import nullcontext
from unittest.mock import patch

from . import publication_mutation as m
from .compile_lab import manifest


class PublicationScoreTest(unittest.TestCase):
    def test_full_campaign_required_for_each_profile(self):
        for profile in ("choice", "cached"):
            self.assertEqual(m.FLOORS[profile], 100)
            all_cases = {name: {name} for name in m.CASES}
            self.assertEqual(m.grade(profile, all_cases), 10)
            for name in all_cases:
                with self.subTest(profile=profile, name=name):
                    with self.assertRaisesRegex(ValueError, "below floor"):
                        m.grade(profile, {**all_cases, name: set()})
                    with self.assertRaisesRegex(ValueError, "incomplete"):
                        m.grade(profile, {k: v for k, v in all_cases.items() if k != name})
                    with self.assertRaisesRegex(ValueError, "unrelated"):
                        m.grade(profile, {**all_cases, name: {name, "RPC error"}})

    def test_match_exactly_once(self):
        for text, before, after in [(b"", b"a", b"b"), (b"aa", b"a", b"b"), (b"a", b"a", b"a")]:
            with self.assertRaises(ValueError):
                m.replace_once(text, before, after)

    def test_edits_apply_to_both_pinned_sources(self):
        for profile in ("choice", "cached"):
            spec = manifest(profile, current=True)
            src = m.gate_sources(profile, spec, current=True)[m.UNIT]
            self.assertEqual(len({m.replace_once(src, *edit) for edit in m.CASES.values()}), 10)

    def test_unhealthy_baseline_and_build_failures_abort(self):
        spec = manifest("choice", current=True)
        with (patch.object(m, "build", return_value=(spec, {"Burst": b"original"})),
              patch.object(m, "local", return_value=nullcontext()),
              patch.object(m, "replay"),
              patch.object(m, "observe") as observe,
              patch.object(m, "compile_units") as compile_units,
              patch.object(m, "grade") as grade):
            observe.return_value = {"depth"}
            with self.assertRaisesRegex(ValueError, "unhealthy"):
                m.run("choice")
            compile_units.assert_not_called()
            observe.return_value = set()
            compile_units.side_effect = subprocess.CalledProcessError(1, "solc")
            with self.assertRaises(subprocess.CalledProcessError):
                m.run("choice")
            compile_units.side_effect = None
            compile_units.return_value = {"Burst": b"original"}
            with self.assertRaisesRegex(ValueError, "no change"):
                m.run("choice")
            compile_units.return_value = {"Burst": b"changed"}
            observe.side_effect = [set(), TimeoutError()]
            with self.assertRaises(TimeoutError):
                m.run("choice")
            grade.assert_not_called()
