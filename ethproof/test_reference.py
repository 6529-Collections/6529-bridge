"""Check offline selection of the public and original Ethereum vectors."""

from pathlib import Path
from subprocess import CalledProcessError, CompletedProcess
from unittest import TestCase
from unittest.mock import patch

from . import historical


class ReferenceTests(TestCase):
    def test_only_pinned_revisions(self):
        for status, revision in ((0, historical.PUBLIC_REV), (1, historical.REV)):
            with self.subTest(revision=revision), patch.object(historical, "run") as probe, \
                    patch.object(historical, "check_output", return_value=b"{}") as read:
                probe.return_value = CompletedProcess([], status)
                self.assertEqual(historical.load(Path("."), "lightclient", "manifest"), {})
                lookup = probe.call_args.args[0]
                self.assertIn("--no-lazy-fetch", lookup)
                self.assertEqual(lookup[-3:], ["cat-file", "-e", historical.PUBLIC_REV + "^{commit}"])
                command = read.call_args.args[0]
                self.assertIn("--no-lazy-fetch", command)
                self.assertEqual(command[-2:], ["show", revision + ":crates/lightclient/tests/fixtures/manifest.json"])

    def test_missing_file_does_not_change_revision(self):
        with patch.object(historical, "run", return_value=CompletedProcess([], 0)), \
                patch.object(historical, "check_output", side_effect=CalledProcessError(128, "git")) as read:
            with self.assertRaises(CalledProcessError):
                historical.load(Path("."), "ethverify", "missing")
            read.assert_called_once()
