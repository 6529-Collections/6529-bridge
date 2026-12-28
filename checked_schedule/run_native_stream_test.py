"""Check both output layouts without a running Validator, compiler or network."""
from contextlib import redirect_stderr
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import run_native_stream as stream


class NativeStream(TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        base = Path(scratch.name).resolve()
        self.validator = base / "validator"
        self.validator.mkdir()
        self.work = base / "work"
        self.work.mkdir()
        self.input = base / "input"
        self.input.mkdir()
        self.output = base / "output"
        self.pin = self.input / "LIVE.json"
        self.live = {"name": "sample", "genesisRoot": "0x" + "11" * 32,
                     "releaseSha256": "22" * 32, "daysSha256": "33" * 32, "tdhFromSlot": None}
        self.raw = json.dumps(self.live).encode()
        self.pin.write_bytes(self.raw)
        self.exe = self.work / "observer"
        self.exe.write_bytes(b"observer")

    def args(self, *flags):
        positional = [self.validator, self.work, self.input, self.pin, self.output]
        return stream.arguments().parse_args([str(p) for p in positional] + list(flags))

    def test_archive_uses_the_same_native_readers(self):
        (self.validator / "crates").mkdir()
        lock = self.validator / "Cargo.lock"
        lock.write_bytes(b"existing\n")
        name, binary, digest = stream.install_reader(self.validator)
        self.assertEqual((name, binary), ("native_stream", "native_stream"))
        self.assertEqual(len(digest), 64)
        src = self.validator / "crates/native_stream/src"
        for name, expected in (("main", stream.SOURCE), ("native_history", stream.history.SOURCE),
                               ("native_evidence", stream.evidence.SOURCE), ("compact_input", stream.COMPACT)):
            self.assertEqual((src / f"{name}.rs").read_bytes(), expected.read_bytes())
        for module in ("native_evidence", "compact_input"):
            self.assertEqual((src / module / "native_history.rs").read_bytes(),
                             b"pub(crate) use crate::native_history::*;\n")
        evidence = stream.evidence
        self.assertEqual((src.parent / "Cargo.toml").read_text(),
                         evidence.MANIFEST.replace(evidence.NAME, "native_stream"))
        self.assertEqual(lock.read_bytes(), b"existing\n" +
                         evidence.LOCK_ENTRY.replace(evidence.NAME, "native_stream").encode())
        with self.assertRaises(FileExistsError):
            stream.install_reader(self.validator)

    def test_modes_freeze_the_trusted_input_before_the_build(self):
        for mode, ms, extra in (("stable", 300000, []), ("compact", 30000, ["--once"])):
            with self.subTest(mode=mode):
                self.pin.write_bytes(self.raw)
                digest = sha256(self.raw).hexdigest()
                args = self.args("--mode", mode, "--slot-ms", str(ms), "--pin-sha256", digest, *extra)

                def build(*params, **kw):
                    self.assertEqual(params, (self.validator, self.work, stream.install_reader))
                    self.assertEqual(kw, {"slot_ms": ms})
                    self.pin.write_bytes(b"changed while compiling")
                    return self.exe, "source"

                def start(command, *, check, stdin):
                    self.assertTrue(check)
                    self.assertIs(stdin, subprocess.DEVNULL)
                    self.assertEqual(command[:6], [self.exe, "--slot-ms", str(ms), "--mode", mode, self.input])
                    self.assertEqual(command[6].read_bytes(), self.raw)
                    self.assertEqual(command[7:], [self.output, *extra])

                with patch.object(stream.history, "build", side_effect=build), \
                        patch.object(subprocess, "run", side_effect=start) as run, \
                        redirect_stderr(StringIO()) as err:
                    stream.run(args)
                run.assert_called_once()
                self.assertFalse(run.call_args.args[0][6].exists())
                metadata = json.loads(err.getvalue())
                self.assertEqual(metadata["pinSha256"], digest)
                self.assertEqual(metadata["mode"], mode)
                self.assertEqual(metadata["validator"], stream.history.STOCK_VALIDATOR if ms == 30000
                                 else stream.history.VALIDATOR)

    def test_bad_pin_rejected_before_build(self):
        with patch.object(stream.history, "build") as build:
            for changes in ({"genesisRoot": None}, {"releaseSha256": "1234"}, {"daysSha256": "broken"},
                            {"tdhFromSlot": 1}, {"slotMs": 30000}, {"slotMs": 300000.0}):
                self.pin.write_text(json.dumps(dict(self.live, **changes)))
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    stream.run(self.args("--mode", "stable"))
            self.pin.write_bytes(self.raw)
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                stream.run(self.args("--mode", "compact", "--pin-sha256", "00" * 32))
            build.assert_not_called()

    def test_reject_overlap_and_keep_control_files_owned_by_the_reader(self):
        with patch.object(stream.history, "build") as build:
            for folder in (self.work, self.validator, self.input):
                args = self.args("--mode", "compact")
                args.output = folder / "results"
                with self.assertRaisesRegex(ValueError, "separate"):
                    stream.run(args)
                self.assertFalse(args.output.exists())
            build.assert_not_called()

    def test_nonzero_exit_propagates_without_reusing_a_different_mode(self):
        args = self.args("--mode", "stable", "--once")
        with patch.object(stream.history, "build", return_value=(self.exe, "src")), \
                patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, "reader")) as run, \
                redirect_stderr(StringIO()), self.assertRaises(subprocess.CalledProcessError):
            stream.run(args)
        run.assert_called_once()
        self.assertFalse(self.output.exists())
