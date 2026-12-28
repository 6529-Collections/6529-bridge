"""Small checks that run without a native archive or Ethereum process."""

import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from eth_hash.auto import keccak

from research.stock_recovery.meter import HELPER

from .compare import parity, payload
from .creation import CUT, LENGTH, assemble, fragment


class DeploymentTests(unittest.TestCase):
    def test_fragment_layout(self):
        for size in (CUT, LENGTH - CUT):
            data = bytes(i % 256 for i in range(size))
            init = fragment(data)
            self.assertEqual(len(init), 11 + size)
            self.assertEqual(int.from_bytes(init[1:3], "big"), size + 1)
            self.assertEqual(init[10:], b"\x00" + data)

    def test_opening_template(self):
        first, second = bytes([1]) * 20, bytes([2]) * 20
        code = assemble(first, second)
        self.assertEqual(len(code), 112)
        self.assertLess(code.index(first), code.index(second))
        self.assertLess(code.index(second), code.index(HELPER))
        self.assertNotEqual(assemble(second, first), code)
        with self.assertRaisesRegex(ValueError, "address width"):
            assemble(first, second[1:])

    def test_same_delivery_after_ten_extra_creations(self):
        old = {"number": 3, "timestamp": 1001, "gas": 9, "slot": 17, "root": "sample"}
        current = dict(old, number=13, timestamp=1011, gas=15)
        parity(old, current)
        for row in (
            dict(current, root="other"),
            dict(current, extra=1),
            dict(current, number=12),
            dict(current, timestamp=1001),
        ):
            with self.assertRaises(ValueError):
                parity(old, row)

    def test_retained_input(self):
        data = b"\x00\xff\x01"
        entry = {
            "number": 1,
            "gas": 200000,
            "gasLimit": 16_000_000,
            "size": len(data),
            "zero": 1,
            "sha256": sha256(data).hexdigest(),
            "calldata": "0x" + keccak(data).hex(),
            "dataFile": "transactions/1.bin",
        }
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "transactions").mkdir()
            (root / entry["dataFile"]).write_bytes(data)
            self.assertEqual(payload(root, entry), data)
            for change in (
                {"zero": 2},
                {"size": 9},
                {"dataFile": "transactions/2.bin"},
                {"calldata": "0x00"},
                {"gas": 16_000_001},
            ):
                with self.assertRaises(ValueError):
                    payload(root, {**entry, **change})
