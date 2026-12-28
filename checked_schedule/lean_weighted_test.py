"""Synthetic quorum boundaries and optional native leanVM packet interoperability."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import lean_weighted as lab


def row(i, weight):
    return i.to_bytes(32, "big"), i.to_bytes(40, "big"), weight


class RosterTest(unittest.TestCase):
    def test_strict_threshold_and_minimum_signers(self):
        for n in (6, 13796):
            rows = [row(i + 1, 2 - i % 2) for i in range(n)]
            tie, passing = lab.masks(n)
            equal = lab.votes(rows, tie)
            self.assertEqual(3 * equal.signed, 2 * equal.total)
            with self.assertRaisesRegex(ValueError, "insufficient"):
                equal.require_quorum()
            quorum = lab.votes(rows, passing)
            quorum.require_quorum()
            self.assertEqual(len(quorum.keys), n // 2 + 1)
            self.assertEqual(quorum.signed, equal.signed + 1)
            self.assertEqual(quorum.keys[-1], rows[-1][1])

    def test_one_unit_above_equality_at_uint64_scale(self):
        maximum = 2**64 - 1
        rows = [row(1, maximum), row(2, maximum), row(3, 1), row(4, maximum - 1)]
        with self.assertRaisesRegex(ValueError, "insufficient"):
            lab.votes(rows, b"\x03").require_quorum()
        lab.votes(rows, b"\x07").require_quorum()

    def test_bitmap_has_one_exact_encoding(self):
        rows = [row(i, 1) for i in range(1, 7)]
        for mask in (b"", b"\x3f\x00", b"\x7f", b"\xbf"):
            with self.subTest(mask=mask), self.assertRaisesRegex(ValueError, "bitmap"):
                lab.votes(rows, mask)

    def test_roster_order_ids_keys_and_weight(self):
        a, b = row(1, 2), row(2, 1)
        for pair in ((b, a), (a, (a[0], b[1], 1)), (a, (b[0], a[1], 1)), (a, row(2, 0))):
            roster = b"".join(lab.SEAT.pack(*entry) for entry in pair)
            with self.subTest(pair=pair), self.assertRaisesRegex(ValueError, "roster entry"):
                lab.decode(roster, lab.root(roster))


class NativePacketTest(unittest.TestCase):
    def test_checker_reconstructs_claims_without_raw_votes(self):
        with TemporaryDirectory() as scratch:
            work = Path(scratch)
            with redirect_stdout(StringIO()) as output:
                lab.prepare(work / "issuer", 6)
            trusted = json.loads(output.getvalue())
            pin, duty = bytes.fromhex(trusted["pin"]), bytes.fromhex(trusted["duty"])
            self.assertEqual(lab.direct(work / "issuer", pin, duty)["individuals"], 4)
            target = work / "packet.bin"
            lab.build(work / "issuer", pin, duty, target)
            roster = (work / "issuer/roster.bin").read_bytes()
            (work / "roster.bin").write_bytes(roster)
            checked = lab.independent(work, pin, duty, target)
            self.assertEqual((checked["claims"], checked["signed"], checked["total"]), (4, 7, 9))
            binding = lab.LeanReference().binding
            packet = target.read_bytes()
            with self.assertRaisesRegex(ValueError, "untrusted"):
                lab.verify(binding, roster, bytes(32), duty, packet)
            with self.assertRaisesRegex(ValueError, "wrong roster or duty"):
                other = bytes([duty[0] ^ 1]) + duty[1:]
                lab.verify(binding, roster, pin, other, packet)
            with self.assertRaisesRegex(ValueError, "insufficient"):
                lab.verify(binding, roster, pin, duty, packet[:72] + b"\x15" + packet[73:])
            # A different light seat passes the same weight check but changes the expected claims.
            with self.assertRaises(binding.LeanPqError):
                lab.verify(binding, roster, pin, duty, packet[:72] + b"\x17" + packet[73:])


if __name__ == "__main__":
    unittest.main()
