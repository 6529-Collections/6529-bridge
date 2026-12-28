"""Check the native claims adapter without a Validator checkout."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from . import run_native_claims as claims


class NativeClaims(TestCase):
    def test_reader_uses_ordinary_node_and_exact_history_module(self):
        with TemporaryDirectory() as tmp:
            client = Path(tmp)
            package, binary, fingerprint = claims.install_reader(client)
            self.assertEqual((package, binary), ("chain-node", "native_claims"))
            root = client / "crates/chain-node/src/bin/native_claims"
            self.assertEqual({p.name for p in root.iterdir()}, {"main.rs", "native_history.rs"})
            self.assertEqual((root / "main.rs").read_bytes(), claims.SOURCE.read_bytes())
            self.assertEqual((root / "native_history.rs").read_bytes(), claims.history.SOURCE.read_bytes())
            expected = sha256()
            for path in (claims.SOURCE, claims.history.SOURCE):
                data = path.read_bytes()
                expected.update(len(data).to_bytes(8, "big"))
                expected.update(data)
            self.assertEqual(fingerprint, expected.hexdigest())

    def test_does_not_replace_existing_reader(self):
        with TemporaryDirectory() as tmp:
            client = Path(tmp)
            source = client / "crates/chain-node/src/bin/native_claims/main.rs"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"existing work")
            with self.assertRaises(FileExistsError):
                claims.install_reader(client)
            self.assertEqual(source.read_bytes(), b"existing work")
