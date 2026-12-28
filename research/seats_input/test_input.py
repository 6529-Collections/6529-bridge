"""Offline wire tests. These toy records do not establish a valid native vote."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from reader.codec import u
from tools.r19.rotation_frames import _body

from .frame import MASK, body, descriptor, mask, participation
from .source import signed_suffix


class WireTests(unittest.TestCase):
    def test_mask_order(self):
        indices = [0, 2, 8, 32, 63]
        self.assertEqual(
            mask(indices), participation(u(8, 4) + bytes.fromhex("0501000001000080"))
        )
        self.assertEqual(mask(range(64)), MASK)
        for wrong in ([1, 1], [5, 1], [64], [-1], [True]):
            with self.assertRaises(ValueError):
                mask(wrong)
        for wrong in (u(7, 4) + bytes(8), u(8, 4) + bytes(7), u(8, 4) + bytes(9)):
            with self.assertRaisesRegex(ValueError, "width"):
                participation(wrong)

    def test_body_and_order(self):
        context = bytes(128)
        votes = [b"SHV1" + u(i, 4) + bytes(152) for i in range(8)]
        for items in ([], votes[:1]):
            encoded, root = body(context, items)
            row = {"context": "0x" + context.hex(), "body": "0x" + encoded.hex()}
            self.assertEqual(root, _body(row, items[0] if items else None))
        encoded, root = body(context, votes)
        self.assertEqual(len(encoded), 146 + 6 + 8 * 164)
        self.assertEqual(encoded[146:152], u(3, 2) + u(8, 4))
        self.assertNotEqual(body(context, votes[::-1])[1], root)

    def test_sidecar_order(self):
        args = (bytes(32), bytes(32), 312, 4, bytes(32))
        signatures = [bytes([i]) * 2264 for i in range(8)]
        expected = descriptor(*args, signatures)
        self.assertNotEqual(expected, descriptor(*args, signatures[::-1]))
        self.assertNotEqual(expected, descriptor(*args, signatures[:-1]))
        with self.assertRaisesRegex(ValueError, "size"):
            descriptor(*args, [bytes(32)])

    def test_wrong_suffix(self):
        with TemporaryDirectory() as d:
            path = Path(d)
            (path / "suffix.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "different Trial 04 suffix"):
                signed_suffix(path)
