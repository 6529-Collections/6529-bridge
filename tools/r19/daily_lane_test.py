"""Case checks for the daily schedule independent of optional signing libraries.

The fixture check with the pinned cryptographic reference is a separate command.
"""

from dataclasses import replace
from itertools import combinations
from unittest import TestCase

from eth_abi import decode, encode
from eth_hash.auto import keccak

from . import daily_lane as lane, daily_lane_check as reader
from .sepolia import ROOT

PIN = bytes.fromhex("73dda1803f0102ed5653e65305f395ceda233f9af9836bfb03dfb5216b454e0f")
KEYS = bytes.fromhex("1a361fd65cb9e3d8003790b655440153e102bab4b5b2b9bf5bf56c19098dfa43")


class ScheduleTest(TestCase):
    def setUp(self):
        self.raw = (ROOT / "fixtures/r19/daily-lane.abi").read_bytes()
        self.rows = decode(reader.TYPES, self.raw)
        net, parent, ids, self.keys, self.renewal, days, self.masks, self.shares, self.records = self.rows
        self.cursor = lane.start(net, ids, reader.FIRST, parent, KEYS)
        self.native = [(net, ids, day) for day in days]
        self.next = lane.enrollment(net, reader.FIRST + lane.TERM, ids, self.renewal)
        self.first = self.native[0]
        self.checked = 0

    def verify(self, pk, msg, sig):
        # A lookup of the exact archived bytes, not a cryptographic check.
        self.checked += 1
        index = int.from_bytes(msg[:8], "big") - reader.FIRST
        keys = self.keys if index < lane.TERM else self.renewal
        pos = keys.index(pk) * lane.SIG
        return sig == self.shares[index][pos:pos + lane.SIG]

    def test_retained_evidence_and_closed_terms(self):
        rows = reader.verify(self, self.raw, PIN, KEYS)
        self.assertEqual((len(rows), self.checked), (16, 96))
        self.assertEqual(sum(len(v.encode()) for v in rows), 3088)
        self.assertEqual(sum(v.length for v in rows), 219024)
        self.assertTrue(all(v.eligible == v.signed for v in rows))

    def test_canonical_packet_and_pins(self):
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            reader.verify(self, self.raw + b"\x00", PIN, KEYS)
        with self.assertRaisesRegex(ValueError, "first keys"):
            reader.verify(self, self.raw, PIN, self.next)
        with self.assertRaisesRegex(ValueError, "day schedule"):
            reader.verify(self, self.raw, KEYS, KEYS)
        altered = list(self.rows)
        altered[-1] = (self.records[1],) + self.records[1:]
        with self.assertRaisesRegex(ValueError, "retained"):
            reader.verify(self, encode(reader.TYPES, altered), PIN, KEYS)
        altered[4] = self.keys
        with self.assertRaisesRegex(ValueError, "reused"):
            reader.verify(self, encode(reader.TYPES, altered), PIN, KEYS)

    def test_all_possible_subsets_count_eligible_weight(self):
        parent = self.cursor
        total, weights = self.first[2][9:11]
        sufficient = []
        for size in range(1, 7):
            for indices in combinations(range(6), size):
                mask = sum(1 << i for i in indices)
                sigs = b"".join(self.shares[0][i * lane.SIG:(i + 1) * lane.SIG] for i in indices)
                selected = sum(weights[i] for i in indices)
                args = (self, parent, self.first, self.keys, lane.ZERO, mask, sigs)
                if 3 * selected <= 2 * total:
                    with self.assertRaisesRegex(ValueError, "insufficient"):
                        lane.accept(*args)
                    continue
                head, record, body = lane.accept(*args)
                self.assertEqual((record.signed, record.eligible), (selected, total))
                self.assertEqual(record.object_hash, keccak(body))
                sufficient.append((head, record))
        self.assertGreater(len(sufficient), 1)
        # Sufficient subsets agree on the next statement, while recording distinct objects.
        self.assertEqual(len(set(h for h, _ in sufficient)), 1)
        self.assertEqual(len(set(r.object_hash for _, r in sufficient)), len(sufficient))
        self.assertEqual(parent.day, reader.FIRST)

    def test_equality_fails_before_any_signature(self):
        day = self.first[2][:9] + (6, (1,) * 6)
        with self.assertRaisesRegex(ValueError, "insufficient"):
            lane.accept(self, self.cursor, self.first[:2] + (day,), self.keys, lane.ZERO,
                        15, self.shares[0][:4 * lane.SIG])
        self.assertEqual(self.checked, 0)

    def test_failed_jobs_do_not_advance(self):
        args = (self, self.cursor, self.first, self.keys, lane.ZERO)
        for mask, data in ((0, b""), (127, self.shares[0]), (True, self.shares[0]), (63, self.shares[0][:-1]),
                           (63, self.shares[1]), (63, self.shares[0][lane.SIG:] + self.shares[0][:lane.SIG])):
            with self.assertRaises(ValueError):
                lane.accept(*args, mask, data)
        after, _, _ = lane.accept(*args, 63, self.shares[0])
        with self.assertRaisesRegex(ValueError, "disconnected"):
            lane.message(after, self.first, self.keys, lane.ZERO)

    def test_wrong_source_or_skipped_day(self):
        with self.assertRaisesRegex(ValueError, "unexpected native"):
            lane.message(self.cursor, (KEYS, *self.first[1:]), self.keys, lane.ZERO)
        with self.assertRaisesRegex(ValueError, "unexpected native"):
            lane.message(self.cursor, (self.first[0], self.first[1][::-1], self.first[2]), self.keys, lane.ZERO)
        with self.assertRaisesRegex(ValueError, "disconnected"):
            lane.message(self.cursor, self.native[1], self.keys, lane.ZERO)
        with self.assertRaisesRegex(ValueError, "rotation"):
            lane.message(self.cursor, self.first, self.keys, self.next)

    def test_transition_and_retirement(self):
        current = self.cursor
        for index in range(16):
            if index == 7:
                with self.assertRaisesRegex(ValueError, "rotation"):
                    lane.message(current, self.native[index], self.keys, lane.ZERO)
            if index == 8:
                with self.assertRaisesRegex(ValueError, "enrollment"):
                    lane.message(current, self.native[index], self.keys, lane.ZERO)
                invalid = replace(current, term=lane.enrollment(current.network, current.day, current.ids, self.keys))
                with self.assertRaisesRegex(ValueError, "retired key"):
                    lane.message(invalid, self.native[index], self.keys, lane.ZERO)
            current, _, _ = lane.accept(self, current, self.native[index], self.keys if index < 8 else self.renewal,
                                        self.next if index == 7 else lane.ZERO, 63, self.shares[index])
        with self.assertRaisesRegex(ValueError, "retired history"):
            lane.message(current, self.native[-1], self.renewal, lane.ZERO)
