"""CE, native roster and independent activation checks with public fixture keys only."""

import unittest
from dataclasses import replace

from eth_hash.auto import keccak

from finality.codec import h
from reader.codec import blob, num, parse, u

from . import Activation, decode, derive, encode, example, parse_list, verify
from .__main__ import vector
from .fixtures import HERE


class ListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = example()
        cls.a = cls.t.previous
        cls.b = cls.t.current
        cls.vectors = parse((HERE / "vectors.json").read_bytes())

    def test_exact_value(self):
        t, b = self.t, self.b
        self.assertEqual(vector(t, include_lists=True), self.vectors["example"])
        self.assertEqual(verify(t.key, t.value, b.entries, t.expected), b)
        self.assertEqual(t.key, bytes.fromhex("0c290000510b"))
        self.assertEqual(len(t.value), 211)
        self.assertEqual(t.value[:4], bytes.fromhex("0c290001"))
        self.assertEqual(t.value[4:36], self.a.root)
        self.assertEqual(t.value[36:48], u(288) + u(20747, 4))
        self.assertEqual(t.value[48:80], b.root)
        self.assertEqual(
            t.value[80:112],
            keccak(b"6529.R20.DerivedListOnly.v1" + t.network + self.a.root + b.root),
        )
        self.assertEqual(t.value[112:122], u(20, 4) + u(1, 2) + u(5, 4))
        self.assertEqual(t.value[122:147], u(80) + u(70) + u(5) + bytes(1))
        self.assertEqual(t.value[147:179], keccak(b.keys))
        self.assertEqual(t.value[179:], keccak(b.weights))
        self.assertEqual(decode(t.key, t.value), t.record)
        self.assertEqual(encode(t.record), t.value)

    def test_membership_and_flags(self):
        old, new = self.a, self.b

        def members(r):
            return {r.keys[j : j + 48] for j in range(0, len(r.keys), 48)}

        self.assertEqual(len(members(old) - members(new)), 1)
        self.assertEqual(len(members(new) - members(old)), 2)
        self.assertEqual(
            new.weights,
            b"".join(
                u(w) + u(f, 1) for w, f in ((19, 2), (3, 1), (5, 0), (51, 2), (2, 1))
            ),
        )
        self.assertNotEqual(new.keys_hash, old.keys_hash)
        self.assertNotEqual(new.keys_hash, keccak(u(new.count, 4) + new.keys))
        self.assertNotEqual(new.weights_hash, keccak(u(new.count, 4) + new.weights))
        self.assertNotEqual(new.keys_hash, keccak(b"".join(sorted(members(new)))))
        self.assertEqual(
            [
                num(new.entries[i + 112 : i + 120])
                for i in range(4, len(new.entries), 122)
            ],
            [19, 3, 5, 51, 2],
        )

    def test_projection_references(self):
        for size in (1000, 2000, 4096):
            case = self.vectors[str(size)]
            old, new = case["previous"], case["current"]
            self.assertEqual(old["keysHash"], new["keysHash"])
            self.assertNotEqual(old["weightsHash"], new["weightsHash"])
            record = decode(blob(case["key"], 6), blob(case["value"], 211))
            self.assertEqual(record.previous_root, blob(old["root"]))
            self.assertEqual(record.count, size)
            self.assertEqual(record.roster_root, blob(new["root"]))
            self.assertEqual(record.keys_hash, blob(new["keysHash"]))
            self.assertEqual(record.weights_hash, blob(new["weightsHash"]))

    def test_malformed_list(self):
        entries = self.b.entries
        rows = [entries[j : j + 122] for j in range(4, len(entries), 122)]
        invalid = [
            entries[:-1],
            entries + b"x",
            u(4, 4) + entries[4:],
            bytes(4),
            u(2, 4) + rows[0] * 2,
            u(2, 4) + rows[1] + rows[0],
        ]
        for pair in (b"\1\1", b"\0\2", b"\2\0"):
            invalid.append(u(1, 4) + rows[0][:-2] + pair)
        key = bytes.fromhex("c0") + bytes(47)
        invalid.append(u(1, 4) + h("KeyId.v1", 4, keccak(key)) + key + rows[0][80:])
        invalid.append(u(1, 4) + bytes(32) + rows[0][32:])
        invalid.append(u(1, 4) + rows[0][:112] + u(0) + rows[0][-2:])
        invalid.append(u(2, 4) + rows[0][:112] + u(2**64 - 1) + rows[0][-2:] + rows[1])
        for raw in invalid:
            with self.assertRaises(ValueError):
                parse_list(self.b.day, raw)

    def test_changed_account_binds_root(self):
        t, b = self.t, self.b
        data = bytearray(b.entries)
        data[84] ^= 1
        changed = parse_list(b.day, bytes(data))
        self.assertEqual(
            (changed.keys_hash, changed.weights_hash), (b.keys_hash, b.weights_hash)
        )
        self.assertNotEqual(changed.root, b.root)
        with self.assertRaises(ValueError):
            parse_list(b.day, bytes(data), b.ce)
        with self.assertRaises(ValueError):
            verify(t.key, t.value, bytes(data), t.expected)

    def test_zero_weight_positions(self):
        # All three legal flag states survive in both the list and its commitment.
        entries = self.b.entries
        mixed = u(2, 4) + entries[4 : 4 + 112] + u(0)
        tail = entries[4 + 122 : 4 + 244]
        hashes = set()
        for first, active in ((0, 0), (1, 0), (0, 1)):
            raw = mixed + bytes([first, active]) + tail
            current = parse_list(self.b.day, raw)
            self.assertEqual(
                (current.count, current.w, current.x, current.f), (2, 3, 0, 3)
            )
            self.assertEqual(current.weights[:9], u(0) + bytes([first + 2 * active]))
            hashes.add(current.weights_hash)
            record = derive(self.t.expected, current)
            self.assertEqual(
                verify(record.key, record.value, raw, self.t.expected), current
            )
            with self.assertRaisesRegex(ValueError, "zero total"):
                parse_list(self.b.day, raw[:-10] + u(0) + tail[-2:])
        self.assertEqual(len(hashes), 3)

    def test_rule_prefix_at_first_fixing_slot(self):
        t = self.t
        clock = {
            "day": 20746,
            "day_start_slot": 0,
            "slot_ms": 300_000,
            "slots_per_epoch": 8,
            "fix_ms": 79_200_000,
            "fix_slot": 264,
            "fix_schedule_root": t.schedule_root,
            "fix_rule_version": 20,
            "suite": 1,
        }
        self.assertEqual(Activation.at_fix(self.a.root, **clock), t.expected)
        # One later slot in the same epoch is not the epoch's first slot.
        for changes in (
            {"fix_slot": 265},
            {"fix_slot": 265, "fix_ms": 79_500_000},
            {"fix_slot": 288, "fix_ms": 86_400_000},
            {"slots_per_epoch": 0},
            {"slot_ms": 0},
            {"slot_ms": 301_000, "fix_slot": 0, "fix_ms": 0},
        ):
            with self.assertRaises(ValueError):
                Activation.at_fix(self.a.root, **(clock | changes))
        stock = Activation.at_fix(
            self.a.root, **(clock | {"slot_ms": 30_000, "fix_slot": 2640})
        )
        self.assertEqual(stock.activation_slot, 2880)
        shifted = Activation.at_fix(
            self.a.root, **(clock | {"day_start_slot": 100, "fix_slot": 364})
        )
        self.assertEqual(shifted.activation_slot, 388)
        for successor in (
            {"schedule_root": keccak(b"other prefix")},
            {"rule_version": 21},
        ):
            with self.assertRaises(ValueError):
                verify(t.key, t.value, self.b.entries, replace(t.expected, **successor))

    def test_activation_context(self):
        t = self.t
        for change in (
            {"activation_slot": 287},
            {"activation_slot": 289},
            {"activation_slot": 288 + 2**32},
            {"previous_root": self.b.root},
            {"schedule_root": self.a.root},
            {"day": 20746},
            {"day": 20748},
            {"rule_version": 19},
            {"rule_version": 65536 + 20},
            {"suite": 2},
        ):
            with self.assertRaises(ValueError):
                verify(t.key, t.value, self.b.entries, replace(t.expected, **change))
        with self.assertRaises(ValueError):
            verify(t.key, t.value, self.a.entries, t.expected)

    def test_record_lengths_and_changes(self):
        t = self.t
        for raw in (t.value[:112] + t.value[114:], t.value[:-1], t.value + b"x"):
            with self.assertRaises(ValueError):
                decode(t.key, raw)
        for key in (
            t.key[:-1],
            t.key + b"x",
            bytes.fromhex("0c17") + t.key[2:],
            t.key[:2] + u(20748, 4),
        ):
            with self.assertRaises(ValueError):
                decode(key, t.value)
        for offset in range(211):
            raw = bytearray(t.value)
            raw[offset] ^= 1
            with self.assertRaises(ValueError, msg=f"field at {offset} was ignored"):
                verify(t.key, bytes(raw), self.b.entries, t.expected)
        for field, value in (
            ("suite", 2),
            ("flags", 2),
            ("x", 76),
            ("w", 2**64),
            ("count", 0),
            ("keys_hash", bytes(33)),
        ):
            with self.assertRaises(ValueError):
                encode(replace(t.record, **{field: value}))
