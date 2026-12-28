"""Offline checks for the isolated Validator evidence runner."""

from argparse import Namespace
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import run_native_evidence as evidence


class NativeEvidence(TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        self.args = Namespace(validator=root / "validator", work=root / "work", input=root / "capture",
                              pin=root / "pin.json", output=root / "export", history_sha256=None, profile=True)
        self.args.validator.mkdir()
        (self.args.input / "genesis").mkdir(parents=True)
        self.pin = {"name": "demo", "genesisRoot": "0x" + "01" * 32, "releaseSha256": "02" * 32}
        self.args.pin.write_text(json.dumps(self.pin), encoding="ascii")
        self.exe = root / "reader"
        self.exe.write_bytes(b"reader")

    def test_profile_does_not_require_a_tip_or_open_blocks(self):
        def reader(argv, *, stdin, check):
            self.assertEqual(argv[:3], [self.exe, "--profile", self.args.input])
            self.assertEqual(json.loads(argv[3].read_bytes()), self.pin)
            self.assertIs(stdin, subprocess.DEVNULL)
            self.assertTrue(check)
            argv[4].mkdir()
            (argv[4] / "profile.json").write_bytes(b"{}")

        with patch.object(evidence.history, "build", return_value=(self.exe, "source")) as build, \
                patch.object(evidence.history, "history") as history, \
                patch.object(subprocess, "run", side_effect=reader):
            evidence.run(self.args)
            history.assert_not_called()
            build.assert_called_once_with(self.args.validator, self.args.work, evidence.install_reader)
        result = json.loads((self.args.output / "reproduction.json").read_bytes())
        self.assertTrue(result["profileOnly"])
        self.assertNotIn("height", result)
        self.assertNotIn("sha256U64BeLengthAndBlock", result)

    def test_profile_rejects_unused_history_checksum(self):
        self.args.history_sha256 = "00" * 32
        with patch.object(evidence.history, "build") as build, self.assertRaisesRegex(ValueError, "history"):
            evidence.run(self.args)
        build.assert_not_called()

    def test_clock_is_explicit_and_bound_to_the_archived_code(self):
        self.args.slot_ms = 30000
        self.pin["slotMs"] = 30000
        self.args.pin.write_text(json.dumps(self.pin), encoding="ascii")

        def reader(argv, **_):
            self.assertEqual(argv[:5], [self.exe, "--slot-ms", "30000", "--profile", self.args.input])
            self.assertEqual(json.loads(argv[5].read_bytes()), {k: v for k, v in self.pin.items() if k != "slotMs"})
            argv[6].mkdir()

        with patch.object(evidence.history, "build", return_value=(self.exe, "src")) as build, \
                patch.object(subprocess, "run", side_effect=reader):
            evidence.run(self.args)
            build.assert_called_once_with(self.args.validator, self.args.work, evidence.install_reader, slot_ms=30000)
        result = json.loads((self.args.output / "reproduction.json").read_bytes())
        self.assertEqual(result["slotMs"], 30000)
        self.assertEqual(result["validator"], "756669ad3bce2bfc89af45da0f9fca295fac6674")

    def test_wrong_clock_or_history_length_cannot_select_another_profile(self):
        with patch.object(evidence.history, "build") as build:
            for requested, declared in [(300000, 30000), (30000, 300000), (30000, 30000.0), (0, 0)]:
                self.args.slot_ms = requested
                self.args.pin.write_text(json.dumps(dict(self.pin, slotMs=declared)), encoding="ascii")
                with self.assertRaisesRegex(ValueError, "slot length"):
                    evidence.run(self.args)
            self.args.slot_ms = 30000
            self.args.profile = False
            self.args.pin.write_text(json.dumps(dict(self.pin, height=51840)), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "18-day"):
                evidence.run(self.args)
            build.assert_not_called()

    def test_stock_prefix_spans_the_eighth_day_boundary(self):
        self.args.slot_ms = 30000
        self.args.profile = False
        self.pin.update(height=23500, historySha256="34" * 32, daysSha256="56" * 32)
        self.args.pin.write_text(json.dumps(self.pin), encoding="ascii")

        def reader(argv, **_):
            self.assertEqual(argv[:4], [self.exe, "--slot-ms", "30000", self.args.input])
            self.assertEqual(json.loads(argv[4].read_bytes()), self.pin)
            argv[5].mkdir()

        with patch.object(evidence.history, "build", return_value=(self.exe, "src")), \
                patch.object(evidence.history, "history", return_value=("34" * 32, 23500)) as history, \
                patch.object(subprocess, "run", side_effect=reader):
            evidence.run(self.args)
            history.assert_called_once_with(self.args.input / "blocks", self.pin, None)

    def test_replay_keeps_pin_validation_and_does_not_publish_failures(self):
        self.args.profile = False
        self.pin.update(height=1, head="0x" + "03" * 32)
        self.args.pin.write_text(json.dumps(self.pin), encoding="ascii")
        with patch.object(evidence.history, "build") as build, self.assertRaisesRegex(ValueError, "SHA-256"):
            evidence.run(self.args)
        build.assert_not_called()
        blocks = self.args.input / "blocks"
        blocks.mkdir()
        (blocks / "1.bin").write_bytes(b"abc")
        self.args.history_sha256 = sha256((3).to_bytes(8, "big") + b"abc").hexdigest()

        def reader(argv, **kwargs):
            self.assertEqual(argv[:2], [self.exe, self.args.input])
            self.assertEqual(json.loads(argv[2].read_bytes()), dict(self.pin, historySha256=self.args.history_sha256))
            argv[3].mkdir()
            (argv[3] / "1.json").write_bytes(b"partial")
            raise subprocess.CalledProcessError(1, argv)

        with patch.object(evidence.history, "build", return_value=(self.exe, "source")), \
                patch.object(subprocess, "run", side_effect=reader), \
                self.assertRaises(subprocess.CalledProcessError):
            evidence.run(self.args)
        self.assertFalse(self.args.output.exists())
        self.assertEqual(json.loads(self.args.pin.read_bytes()), self.pin)

    def test_pinned_archive_includes_exact_reader_sources_and_keeps_dependencies_locked(self):
        lock = self.args.validator / "Cargo.lock"
        lock.write_bytes(b"existing\n")

        def command(argv, *, cwd, env, stdin, check):
            self.assertIs(stdin, subprocess.DEVNULL)
            self.assertTrue(check)
            self.assertEqual(env["CARGO_NET_OFFLINE"], "true")
            self.assertEqual(env["GIT_NO_REPLACE_OBJECTS"], "1")
            self.assertEqual(env["CARGO_TARGET_DIR"], str(self.args.work / "target"))
            if argv[0] == "git":
                self.assertEqual(cwd, self.args.validator)
                self.assertEqual(argv[1], "archive")
                self.assertEqual(argv[-1], "4a1921b44b1923706c4a0ebec6cb48c298b2751a")
                with tarfile.open(argv[3].removeprefix("--output="), "w") as archive:
                    directory = tarfile.TarInfo("crates")
                    directory.type = tarfile.DIRTYPE
                    archive.addfile(directory)
                    archive.add(lock, arcname="Cargo.lock")
            else:
                self.assertEqual(argv[:3], ["cargo", "+1.96.0", "build"])
                self.assertTrue({"--locked", "--offline", "--release", "--bin", "native_evidence"} <= set(argv))
                self.assertNotIn("--features", argv)
                src = cwd / "crates/native_evidence/src"
                self.assertEqual((src / "main.rs").read_bytes(), evidence.SOURCE.read_bytes())
                self.assertEqual((src / "native_history.rs").read_bytes(), evidence.history.SOURCE.read_bytes())
                self.assertEqual((cwd / "Cargo.lock").read_bytes(), lock.read_bytes() + evidence.LOCK_ENTRY.encode())

        with patch.object(subprocess, "run", side_effect=command) as calls:
            evidence.history.build(self.args.validator, self.args.work, evidence.install_reader)
            self.assertEqual(calls.call_count, 2)
        self.assertEqual(lock.read_bytes(), b"existing\n")
        self.assertEqual(list(self.args.work.iterdir()), [])
