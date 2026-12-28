"""List-level CAP_INACTIVE checks. The caller supplies state-authenticated values."""

import unittest
from dataclasses import replace

from . import CAP_INACTIVE, decode, derive, example, parse_list, verify


class CapInactiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = example()
        cls.r = cls.t.current
        cls.ce = cls.r.ce[:-1] + bytes([CAP_INACTIVE])
        cls.flagged = parse_list(cls.r.day, cls.r.entries, cls.ce)
        cls.record = derive(cls.t.expected, cls.flagged)

    def test_complete_matching_roster(self):
        t, r = self.t, self.r
        self.assertEqual(self.flagged, replace(r, ce=self.ce, flags=1))
        self.assertEqual(self.record.value, t.value[:146] + b"\1" + t.value[147:])
        self.assertEqual(decode(t.key, self.record.value), self.record)
        self.assertEqual(
            verify(t.key, self.record.value, r.entries, t.expected, roster_ce=self.ce),
            self.flagged,
        )
        self.assertEqual(
            verify(t.key, t.value, r.entries, t.expected, roster_ce=r.ce), r
        )
        self.assertEqual(parse_list(r.day, r.entries), r)

    def test_detached_or_mismatched_flags(self):
        t, r = self.t, self.r
        with self.assertRaisesRegex(ValueError, "detached"):
            derive(t.expected, replace(r, flags=1))
        for raw, ce in (
            (self.record.value, None),
            (self.record.value, r.ce),
            (t.value, self.ce),
            (self.record.value, 1),
            (self.record.value, b"\x01"),
        ):
            with self.assertRaises(ValueError):
                verify(t.key, raw, r.entries, t.expected, roster_ce=ce)

    def test_every_other_roster_byte_is_checked(self):
        r = self.r
        for i in range(100):
            ce = bytearray(self.ce)
            ce[i] ^= 1
            with self.assertRaisesRegex(ValueError, "different 0c17"):
                parse_list(r.day, r.entries, bytes(ce))
        for ce in (self.ce[:-1], self.ce + b"\x01"):
            with self.assertRaisesRegex(ValueError, "length"):
                parse_list(r.day, r.entries, ce)

    def test_no_kept_or_unknown_flags(self):
        r = self.r
        for flag in range(2, 256):
            raw = bytes([flag])
            with self.assertRaisesRegex(ValueError, "flags"):
                parse_list(r.day, r.entries, r.ce[:-1] + raw)
            with self.assertRaisesRegex(ValueError, "flags"):
                decode(self.t.key, self.t.value[:146] + raw + self.t.value[147:])
