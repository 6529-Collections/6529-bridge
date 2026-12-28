"""Small controls for the long-history reader. No compiler or signer."""

import json
import unittest
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from checked_schedule import run_native_history as history

from .__main__ import matches, validate
from .archive import blocks, write
from .build import once


def frame(h):
    body = bytearray(480)
    body[:4] = bytes.fromhex("41030001")
    body[8:40] = b"a" * 32
    body[40:44] = (1 + h // 288).to_bytes(4, "big")
    body[44:60] = h.to_bytes(8, "big") * 2
    return len(body).to_bytes(8, "big") + body


def unpack(data, expected=None):
    if expected is None:
        expected = sha256(data).hexdigest()
    return list(blocks(BytesIO(data), 2, b"a" * 32, expected))


class Reader(unittest.TestCase):
    def test_lengths(self):
        data = frame(1) + frame(2)
        self.assertEqual(unpack(data), [(1, frame(1)[8:]), (2, frame(2)[8:])])
        for bad in (b"", data[:-1], data + b"x", data[7:], data[:8] + data[9:], b"\xff" * 8):
            with self.assertRaises(ValueError):
                unpack(bad)
        with self.assertRaises(ValueError):
            unpack(data, "00" * 32)

    def test_chain_and_order(self):
        with self.assertRaises(ValueError):
            unpack(frame(2) + frame(1))
        for offset in (0, 8, 40, 44, 52):
            data = bytearray(frame(1) + frame(2))
            data[8 + offset] ^= 1
            with self.assertRaises(ValueError):
                unpack(data)

    def test_profile_difference(self):
        reference = b'{"releaseSha256":"0x1234", "network":"n"}'
        unprefixed = reference.replace(b"0x", b"")
        self.assertTrue(matches("rows/profile.json", reference, reference))
        self.assertFalse(matches("rows/profile.json", reference, unprefixed))
        for changed in (unprefixed.replace(b"34", b"36"), unprefixed.replace(b'"n"', b'"m"')):
            with self.assertRaises(ValueError):
                matches("rows/profile.json", reference, changed)
        with self.assertRaises(ValueError):
            matches("rows/1.json", reference, unprefixed)

    def test_build_guards(self):
        with self.assertRaises(ValueError):
            history.build_pinned(None, None, None, "0" * 40)
        self.assertEqual(once("abc", "b", "B"), "aBc")
        for name in ("", "aba"):
            with self.assertRaises(ValueError):
                once(name, "a", "A")

    def test_restart_and_finality(self):
        with TemporaryDirectory() as temp:
            rows = Path(temp).resolve(strict=True)
            pin = {
                "head": "h",
                "height": 40,
                "finalizedRoot": "f",
                "finalizedHeight": 24,
                "finalizedEpoch": 3,
                "recordSha256": "r",
            }
            anchor = {"network": "n", "genesisRoot": "g", "fullSchedule": "s"}
            valid = dict(
                pin,
                readPortMatched=True,
                reopenedMemoryStoreMatched=True,
                network="n",
                genesis="g",
                activatedRoot="s",
                scheduleRoot="s",
                observedRecords=2,
                tdhDaysSupplied=list(range(20746, 21113)),
            )
            p = rows / "summary.json"
            write(p, json.dumps(valid).encode())
            self.assertEqual(validate(rows, anchor, pin), valid)
            with self.assertRaises(FileExistsError):
                write(p, b"replacement")
            for name in valid:
                p.write_text(json.dumps({**valid, name: None}))
                with self.assertRaises(ValueError):
                    validate(rows, anchor, pin)


if __name__ == "__main__":
    unittest.main()
