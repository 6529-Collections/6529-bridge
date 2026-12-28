"""Check portable history proof reader wiring without a Validator checkout."""

import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from . import run_native_opening as opening


class NativeOpening(TestCase):
    def test_native_module_pin_and_line_endings(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "history_proof.rs"
            path.write_bytes(b"placeholder\r\n")
            with self.assertRaises(ValueError):
                opening.module_bytes(path)
            canonical = b"placeholder\n"
            with mock.patch.object(opening, "PROOF_SHA256", sha256(canonical).hexdigest()):
                self.assertEqual(opening.module_bytes(path), canonical)
                path.write_bytes(b"changed\n")
                with self.assertRaises(ValueError):
                    opening.module_bytes(path)

    def test_position_bounds(self):
        self.assertEqual(opening.transaction("1867:0"), [1867, 0])
        for malformed in ("", "1", "1:0:0", "-1:4", "0:0", "1:-1", "1:65536", f"{2**64}:0"):
            with self.subTest(position=malformed), self.assertRaises(argparse.ArgumentTypeError):
                opening.transaction(malformed)

    def test_reuses_existing_replay_and_refuses_module_replacement(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "crates/chain-block/src"
            src.mkdir(parents=True)
            lib = src / "lib.rs"
            lib.write_bytes(b"// existing\n")
            package, binary, fingerprint = opening.install_reader(root, b"// module\n")
            self.assertEqual((package, binary), ("chain-node", "native_opening"))
            self.assertEqual(len(fingerprint), 64)
            self.assertEqual(lib.read_bytes(), b"// existing\n\npub mod history_proof;\n")
            bins = root / "crates/chain-node/src/bin/native_opening"
            self.assertEqual((bins / "native_history.rs").read_bytes(), opening.history.SOURCE.read_bytes())
            self.assertEqual((bins / "main.rs").read_bytes(), opening.SOURCE.read_bytes())
            with self.assertRaises(FileExistsError):
                opening.install_reader(root, b"// other\n")
            self.assertEqual((src / "history_proof.rs").read_bytes(), b"// module\n")
