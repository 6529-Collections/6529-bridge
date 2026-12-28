"""Offline checks of the native block exporter, with no fixture or key material."""

from argparse import Namespace
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import run_native_extract as runner


def checksum(*items):
    return sha256(b"".join(len(item).to_bytes(8, "big") + item for item in items)).hexdigest()


class NativeExtract(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.args = Namespace(validator=root / "validator", input=root / "snapshot", work=root / "work",
                              pin=root / "target.json", descendant=root / "later.json", output=root / "export")
        self.args.validator.mkdir()
        self.args.input.mkdir()
        self.target = {"name": "synthetic", "genesisRoot": "0x" + "01" * 32, "releaseSha256": "02" * 32,
                       "head": "0x" + "03" * 32, "height": 1, "slot": 7, "tdhFromSlot": None}
        self.later = {**self.target, "head": "0x" + "04" * 32, "height": 2, "slot": 44,
                      "finalizedHeight": 1, "finalizedRoot": self.target["head"], "finalizedEpoch": 1}
        runner.write_json(self.args.pin, self.target)
        runner.write_json(self.args.descendant, self.later)
        self.pins = runner.select(self.target, self.later)

    def stage(self, dest):
        (dest / "blocks").mkdir(parents=True)
        (dest / "blocks/1.bin").write_bytes(b"ab")
        (dest / "blocks/2.bin").write_bytes(b"c")
        summary = {"anchor": self.target["genesisRoot"], "missedSlots": 42, "bytes": 3,
                   "target": {"height": 1, "slot": 7, "root": self.target["head"], "historySha256": checksum(b"ab")},
                   "selected": {"height": 2, "slot": 44, "root": self.later["head"],
                                "historySha256": checksum(b"ab", b"c")}}
        runner.write_json(dest / "summary.json", summary)
        return summary

    def test_slots_and_checkpoints_may_be_skipped_but_heights_must_connect(self):
        self.stage(self.args.output)
        self.assertEqual(runner.check_output(self.args.output, self.pins), checksum(b"ab", b"c"))
        (self.args.output / "blocks/1.bin").unlink()
        with self.assertRaisesRegex(ValueError, "number of blocks"):
            runner.check_output(self.args.output, self.pins)

    def test_same_payload_different_block_boundaries_or_empty_block(self):
        self.stage(self.args.output)
        (self.args.output / "blocks/1.bin").write_bytes(b"a")
        (self.args.output / "blocks/2.bin").write_bytes(b"bc")
        with self.assertRaisesRegex(ValueError, "target history checksum"):
            runner.check_output(self.args.output, self.pins)
        (self.args.output / "blocks/1.bin").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "Empty block"):
            runner.check_output(self.args.output, self.pins)

    def test_independent_checksums_for_earlier_target_and_later_tip(self):
        self.stage(self.args.output)
        self.target["historySha256"] = "0x" + checksum(b"ab").upper()
        self.later["historySha256"] = checksum(b"ab", b"c")
        self.assertEqual(runner.check_output(self.args.output, self.pins), self.later["historySha256"])
        self.later["historySha256"] = self.target["historySha256"]
        with self.assertRaisesRegex(ValueError, "selected history checksum"):
            runner.check_output(self.args.output, self.pins)

    def test_base_only_and_combined_pins(self):
        plain = runner.select(self.target, None)
        self.assertEqual(plain["target"], plain["selected"])
        combined = runner.select(self.later, None)
        self.assertEqual(combined["target"]["head"], self.target["head"])
        self.assertEqual(combined["target"]["height"], self.target["height"])
        self.assertEqual(combined["selected"], self.later)
        self.assertNotIn("historySha256", combined["target"])

    def test_inconsistent_genesis_schedule_and_target(self):
        for key, value in (("name", "different"), ("genesisRoot", "08" * 32), ("releaseSha256", "09" * 32),
                           ("tdhFromSlot", 10), ("finalizedHeight", 2), ("finalizedRoot", "10" * 32),
                           ("height", 1), ("height", True), ("slot", -1), ("head", "bad")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                runner.select(self.target, {**self.later, key: value})
        for key in ("finalizedRoot", "finalizedHeight"):
            with self.assertRaises(ValueError):
                runner.select(self.target, {k: v for k, v in self.later.items() if k != key})

    def test_endpoint_and_slot_are_checked_separately(self):
        summary = self.stage(self.args.output)
        for role in ("target", "selected"):
            for key, bad in (("root", "05" * 32), ("height", 5), ("slot", 50)):
                changed = {**summary, role: {**summary[role], key: bad}}
                runner.write_json(self.args.output / "summary.json", changed)
                with self.subTest(role=role, key=key), self.assertRaises(ValueError):
                    runner.check_output(self.args.output, self.pins)

    def test_pinned_archive_without_test_features_or_checkout_edits(self):
        def command(argv, *, cwd, env, stdin, check):
            self.assertIs(stdin, subprocess.DEVNULL)
            self.assertTrue(check)
            self.assertEqual(env["GIT_NO_REPLACE_OBJECTS"], "1")
            self.assertEqual(env["CARGO_NET_OFFLINE"], "true")
            self.assertEqual(env["CARGO_TARGET_DIR"], str(self.args.work / "target"))
            if argv[0] == "git":
                self.assertEqual(cwd, self.args.validator)
                self.assertEqual(argv[1], "archive")
                self.assertEqual(argv[-1], runner.VALIDATOR)
                with tarfile.open(argv[3].removeprefix("--output="), "w") as archive:
                    directory = tarfile.TarInfo("crates/chain-node/src")
                    directory.type = tarfile.DIRTYPE
                    archive.addfile(directory)
            else:
                self.assertNotEqual(cwd, self.args.validator)
                self.assertEqual(argv[:3], ["cargo", "+1.96.0", "build"])
                self.assertTrue({"--locked", "--offline", "--release", "--bin", "native_extract"} <= set(argv))
                self.assertFalse({"--features", "--all-features", "--tests"} & set(argv))
                source = cwd / "crates/chain-node/src/bin/native_extract.rs"
                self.assertEqual(source.read_bytes(), runner.SOURCE.read_bytes())

        with patch.object(runner.subprocess, "run", side_effect=command) as calls:
            runner.build(self.args.validator, self.args.work)
            self.assertEqual(calls.call_count, 2)
        self.assertEqual(list(self.args.validator.iterdir()), [])
        self.assertEqual(list(self.args.work.iterdir()), [])

    def test_failed_export_does_not_publish_partial_results(self):
        def fail(argv, **_):
            self.assertEqual(json.loads(argv[2].read_bytes()), self.pins)
            self.stage(argv[4])
            raise subprocess.CalledProcessError(1, argv)

        prior = self.args.pin.read_bytes()
        with patch.object(runner, "build", return_value=(Path("reader"), "unused")), \
                patch.object(runner.subprocess, "run", side_effect=fail), self.assertRaises(subprocess.CalledProcessError):
            runner.run(self.args)
        self.assertFalse(self.args.output.exists())
        self.assertEqual(self.args.pin.read_bytes(), prior)

    def test_preserves_both_inputs_and_produces_an_explicit_replay_pin(self):
        def extract(argv, *, stdin, check):
            self.assertIs(stdin, subprocess.DEVNULL)
            self.assertTrue(check)
            self.assertEqual(argv[1], self.args.input.resolve())
            self.stage(argv[4])

        prior = [p.read_bytes() for p in (self.args.pin, self.args.descendant)]
        with patch.object(runner, "build", return_value=(Path("reader"), "unused")), \
                patch.object(runner.subprocess, "run", side_effect=extract):
            runner.run(self.args)
        pin = json.loads((self.args.output / "replay-pin.json").read_bytes())
        self.assertEqual(pin, {**self.later, "historySha256": checksum(b"ab", b"c")})
        self.assertEqual([p.read_bytes() for p in (self.args.pin, self.args.descendant)], prior)

    def test_refuses_prior_output_and_input_overlap_before_build(self):
        self.stage(self.args.output)
        with patch.object(runner, "build") as build:
            with self.assertRaisesRegex(ValueError, "fresh"):
                runner.run(self.args)
            self.assertEqual((self.args.output / "blocks/1.bin").read_bytes(), b"ab")
            self.args.output = self.args.input / "new"
            with self.assertRaisesRegex(ValueError, "outside"):
                runner.run(self.args)
            build.assert_not_called()
