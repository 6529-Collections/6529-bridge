"""Offline reader selection and compact opening output isolation."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import compact_input


class CompactInput(TestCase):
    def test_uses_the_same_pinned_history_source_and_no_test_chain(self):
        with TemporaryDirectory() as scratch:
            base = Path(scratch)
            package, name, source = compact_input.install_reader(base)
            self.assertEqual((package, name), ("chain-node", "compact_input"))
            folder = base / "crates/chain-node/src/bin/compact_input"
            digest = sha256()
            for filename, expected in [("main.rs", compact_input.SOURCE),
                                       ("native_history.rs", compact_input.history.SOURCE)]:
                data = (folder / filename).read_bytes()
                self.assertEqual(data, expected.read_bytes())
                digest.update(len(data).to_bytes(8, "big"))
                digest.update(data)
            self.assertEqual(source, digest.hexdigest())
            with self.assertRaises(FileExistsError):
                compact_input.install_reader(base)

    def test_stock_replay_forwards_the_clock_and_pins_without_rewriting_inputs(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch).resolve()
            blocks = root / "blocks"
            blocks.mkdir()
            (blocks / "1.bin").write_bytes(b"abc")
            pin = dict(height=1, historySha256=sha256((3).to_bytes(8, "big") + b"abc").hexdigest(),
                       daysSha256="11" * 32, genesisRoot="22" * 32, releaseSha256="33" * 32)
            pin_path = root / "pin.json"
            pin_path.write_text(json.dumps(pin), encoding="utf-8")
            exe = root / "reader"
            exe.write_bytes(b"fixture")
            args = compact_input.history.arguments("", clock=True).parse_args(
                [str(p) for p in [root, root / "work", root, pin_path, root / "out"]] + ["--slot-ms", "30000"])

            def reader(command, *, stdin, check):
                self.assertEqual(command[:4], [exe, "--slot-ms", "30000", root])
                self.assertIs(stdin, subprocess.DEVNULL)
                self.assertTrue(check)
                self.assertEqual(json.loads(command[4].read_bytes()), pin)
                command[5].mkdir()
                (command[5] / "partial").touch()
                raise subprocess.CalledProcessError(1, command)

            with patch.object(compact_input.history, "build", return_value=(exe, "src")) as build, \
                    patch.object(subprocess, "run", side_effect=reader), \
                    self.assertRaises(subprocess.CalledProcessError):
                compact_input.history.run(args, install=compact_input.install_reader)
            build.assert_called_once_with(root, root / "work", compact_input.install_reader, slot_ms=30000)
            self.assertFalse(args.output.exists())
            self.assertEqual(json.loads(pin_path.read_bytes()), pin)
