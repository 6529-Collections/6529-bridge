"""Exercise the replay runner without a Validator checkout or generated history."""

from argparse import Namespace
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import run_native_history as runner


class NativeHistory(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.blocks = self.root / "blocks"
        self.blocks.mkdir()
        (self.blocks / "1.bin").write_bytes(b"ab")
        (self.blocks / "2.bin").write_bytes(b"c")
        self.digest = sha256((2).to_bytes(8, "big") + b"ab").hexdigest()
        self.pin = self.root / "pin.json"
        self.pin.write_text('{"height":1}', encoding="ascii")
        self.args = Namespace(input=self.root, validator=self.root / "source", work=self.root / "work",
                              pin=self.pin, output=self.root / "result", history_sha256="0x" + self.digest)
        self.args.validator.mkdir()

    def test_uses_the_pinned_prefix_and_checks_both_sources(self):
        pin = {"height": 1, "historySha256": self.digest}
        self.assertEqual(runner.history(self.blocks, pin, None), (self.digest, 2))
        self.assertEqual(runner.history(self.blocks, pin, "0x" + self.digest.upper()), (self.digest, 2))
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            runner.history(self.blocks, pin, "00" * 32)

    def test_rejects_missing_or_malformed_pins(self):
        for bad in (None, True, "", "00" * 31, "z" * 64):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                runner.history(self.blocks, {"height": 1}, bad)
        for height in (False, True, 0, -1, 1.5, "1"):
            with self.subTest(height=height), self.assertRaises(ValueError):
                runner.history(self.blocks, {"height": height}, self.digest)

    def test_preserves_block_boundaries(self):
        both = sha256((2).to_bytes(8, "big") + b"ab" + (1).to_bytes(8, "big") + b"c").hexdigest()
        self.assertEqual(runner.history(self.blocks, {"height": 2}, both), (both, 3))
        (self.blocks / "1.bin").write_bytes(b"a")
        (self.blocks / "2.bin").write_bytes(b"bc")
        with self.assertRaisesRegex(ValueError, "differs"):
            runner.history(self.blocks, {"height": 2}, both)

    def test_rejects_missing_or_empty_blocks_before_build(self):
        with patch.object(runner, "build") as build:
            (self.blocks / "1.bin").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Empty"):
                runner.run(self.args)
            (self.blocks / "1.bin").unlink()
            with self.assertRaises(FileNotFoundError):
                runner.run(self.args)
            build.assert_not_called()

    def test_isolated_pinned_archive_and_offline_build(self):
        def command(argv, *, cwd, env, stdin, check):
            self.assertIs(stdin, subprocess.DEVNULL)
            self.assertTrue(check)
            self.assertEqual(env["GIT_NO_REPLACE_OBJECTS"], "1")
            self.assertEqual(env["CARGO_NET_OFFLINE"], "true")
            self.assertEqual(env["CARGO_TARGET_DIR"], str(self.args.work / "target"))
            if argv[0] == "git":
                self.assertEqual(cwd, self.args.validator)
                self.assertEqual(argv[-1], runner.VALIDATOR)
                self.assertEqual(argv[1], "archive")
                with tarfile.open(argv[3].removeprefix("--output="), "w") as archive:
                    directory = tarfile.TarInfo("crates/chain-node/src")
                    directory.type = tarfile.DIRTYPE
                    archive.addfile(directory)
            else:
                self.assertNotEqual(cwd, self.args.validator)
                self.assertEqual(argv[:3], ["cargo", "+1.96.0", "build"])
                self.assertTrue({"--locked", "--offline", "--release", "--bin", "native_history"} <= set(argv))
                self.assertNotIn("--features", argv)
                self.assertEqual((cwd / "crates/chain-node/src/bin/native_history.rs").read_bytes(),
                                 runner.SOURCE.read_bytes())

        with patch.object(runner.subprocess, "run", side_effect=command) as calls:
            runner.build(self.args.validator, self.args.work)
            self.assertEqual(calls.call_count, 2)
        self.assertEqual(list(self.args.validator.iterdir()), [])
        self.assertEqual(list(self.args.work.iterdir()), [])

    def test_failed_reader_never_publishes_partial_results(self):
        def fail(argv, **_):
            self.assertEqual(json.loads(argv[2].read_bytes())["historySha256"], self.digest)
            argv[3].mkdir()
            (argv[3] / "record.bin").write_bytes(b"partial")
            raise subprocess.CalledProcessError(1, argv)

        original = self.pin.read_bytes()
        with patch.object(runner, "build", return_value=(Path("reader"), "unused")), \
                patch.object(runner.subprocess, "run", side_effect=fail), \
                self.assertRaises(subprocess.CalledProcessError):
            runner.run(self.args)
        self.assertFalse(self.args.output.exists())
        self.assertEqual(self.pin.read_bytes(), original)

    def test_existing_results_are_preserved(self):
        self.args.output.mkdir()
        old = self.args.output / "record.bin"
        old.write_bytes(b"prior")
        with patch.object(runner, "build") as build, self.assertRaisesRegex(ValueError, "fresh"):
            runner.run(self.args)
        build.assert_not_called()
        self.assertEqual(old.read_bytes(), b"prior")
