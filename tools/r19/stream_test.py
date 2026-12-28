"""Exercise the local validator handoff without a build, signer or network."""

import json
from pathlib import Path
import tempfile
from unittest import TestCase

from .sepolia import HISTORY
from .stream import calls, follow


class StreamTest(TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name)
        self.row = json.loads(HISTORY.read_bytes())["blocks"][0]
        self.checked = {k: self.row[k] for k in ("slot", "height", "root", "finalizedRoot")}
        self.input = self.directory / "432.json"
        self.input.write_text(json.dumps(self.row))
        self.output = self.directory / "checked-432.json"

    def test_requires_second_process(self):
        with self.assertRaises(TimeoutError):
            follow(self.directory, 432, 0)
        self.output.write_text(json.dumps(self.checked))
        self.assertEqual(follow(self.directory, 432, 0), self.row)

    def test_disagreement_stops_delivery(self):
        for field in self.checked:
            with self.subTest(field=field):
                self.output.write_text(json.dumps({**self.checked, field: None}))
                with self.assertRaisesRegex(ValueError, "disagreement"):
                    follow(self.directory, 432, 0)

    def test_wrong_position_in_source(self):
        self.output.write_text(json.dumps(self.checked))
        self.input.write_text(json.dumps({**self.row, "height": self.row["height"] + 1}))
        with self.assertRaisesRegex(ValueError, "disagreement"):
            follow(self.directory, 432, 0)

    def test_empty_address_or_short_history(self):
        for address, end in (("0x" + "00" * 20, 444), ("0x" + "01" * 20, 443)):
            with self.assertRaises(ValueError):
                next(calls(self.directory, address, end))
