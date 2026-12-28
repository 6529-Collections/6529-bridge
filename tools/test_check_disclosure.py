import hashlib
from pathlib import Path
import tempfile
import unittest

from tools.check_disclosure import LEDGER, ROOT, verify


class DisclosureTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.ledger = self.root / LEDGER
        self.ledger.parent.mkdir()
        self.header = (ROOT / LEDGER).read_bytes().splitlines()[0] + b"\n"
        self.module = "research/indexed/cached/Burst.sol"
        self.row = next(r for r in (ROOT / LEDGER).read_bytes().splitlines(keepends=True)
                        if r.split(b"\t")[1] == self.module.encode())
        self.ledger.write_bytes(self.header + self.row)
        path = self.root / self.module
        path.parent.mkdir(parents=True)
        path.write_bytes((ROOT / self.module).read_bytes())

    def test_archive_and_new_material(self):
        self.assertEqual(verify(self.root), 1)
        (self.root / "new.abi").write_bytes(b"example")
        with self.assertRaisesRegex(ValueError, "Classify"):
            verify(self.root)

    def test_changed_or_missing_file(self):
        path = self.root / self.module
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed bytes"):
            verify(self.root)
        path.unlink()
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            verify(self.root)

    def test_mislabelled_or_duplicate_reference(self):
        for bad in (self.row.replace(b"aztec", b"bridge"),
                    self.row.replace(b"Stage3Verifier.sol", b"P128Field.sol"),
                    self.row + self.row):
            with self.subTest(row=bad), self.assertRaises(ValueError):
                self.ledger.write_bytes(self.header + bad)
                verify(self.root)

    def test_rehashed_file_still_needs_mit_identifier(self):
        path = self.root / self.module
        contents = path.read_bytes().split(b"\n", 1)[1]
        path.write_bytes(contents)
        fields = self.row.split(b"\t")
        fields[2] = hashlib.sha256(contents).hexdigest().encode()
        self.ledger.write_bytes(self.header + b"\t".join(fields))
        with self.assertRaisesRegex(ValueError, "MIT identifier"):
            verify(self.root)
