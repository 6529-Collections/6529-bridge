"""Independent byte-level checks of candidate registration records."""

import unittest
from dataclasses import replace

from eth_hash.auto import keccak

from reader.codec import u
from research.r20_list import decode as decode_v1
from research.r20_list import verify as verify_v1

from . import compare, decode, encode, examples, verify


class BindingsTests(unittest.TestCase):
    def test_same_primary_different_backup_pool(self):
        # Everyone is eligible and seat 0 is the fixed primary in this example.
        # No draw or signature is simulated.
        def pool(r):
            rows = [r.entries[i : i + 122] for i in range(4, len(r.entries), 122)]
            return sum(
                int.from_bytes(row[112:120], "big")
                for row in rows
                if row[80:112] != rows[0][80:112]
            )

        old = self.cases["same-list"].current
        moved = self.cases["changed-account"].current
        self.assertEqual(
            (old.keys_hash, old.weights_hash), (moved.keys_hash, moved.weights_hash)
        )
        self.assertEqual((pool(old), pool(moved)), (99, 77))

    @classmethod
    def setUpClass(cls):
        cls.cases = examples()

    def test_exact_layout_and_hash_inputs(self):
        for t in self.cases.values():
            r = t.current
            c = compare(t)
            raw = r.entries
            rows = [raw[k : k + 122] for k in range(4, len(raw), 122)]
            # Independent offsets. 32-byte ID, compressed public key, account, weight, flags.
            pairs = b"".join(row[32:112] for row in rows)
            weights = b"".join(
                row[112:120] + u(row[120] + 2 * row[121], 1) for row in rows
            )
            self.assertEqual(c.current.pairs, pairs)
            self.assertEqual(c.current.weights_hash, keccak(weights))
            self.assertEqual(len(pairs), 80 * r.count)
            self.assertEqual(c.v1, t.value)
            self.assertEqual(len(c.v2), 211)
            self.assertEqual(
                c.v2,
                bytes.fromhex("0c290002")
                + t.value[4:147]
                + keccak(pairs)
                + keccak(weights),
            )
            self.assertEqual(encode(decode(t.key, c.v2)), c.v2)
            self.assertEqual(
                verify(t.key, c.v2, raw, t.expected, roster_ce=r.ce), c.current
            )

    def test_wrong_schema_or_preimage(self):
        t = self.cases["changed-account"]
        c = compare(t)
        old, new = c.previous, c.current
        with self.assertRaises(ValueError):
            decode_v1(t.key, c.v2)
        with self.assertRaises(ValueError):
            decode(t.key, c.v1)
        with self.assertRaises(ValueError):
            verify_v1(t.key, c.v2, t.current.entries, t.expected)
        pairs = new.pairs
        for wrong in (
            new.keys_hash,
            old.pairs_hash,
            keccak(u(new.roster.count, 4) + pairs),
            keccak(pairs[80:] + pairs[:80]),
            keccak(new.roster.entries),
            keccak(
                new.roster.keys
                + b"".join(pairs[i + 48 : i + 80] for i in range(0, len(pairs), 80))
            ),
        ):
            with self.assertRaises(ValueError):
                verify(
                    t.key,
                    c.v2[:147] + wrong + c.v2[179:],
                    t.current.entries,
                    t.expected,
                )
        with self.assertRaises(ValueError):
            verify(
                t.key, c.v2, t.current.entries, replace(t.expected, activation_slot=287)
            )
        with self.assertRaises(ValueError):
            verify(t.key, c.v2, t.previous.entries, t.expected)

    def test_updates(self):
        for name, expected in {
            "same-list": (True, True, True),
            "new-list": (False, False, False),
            "changed-weight": (True, True, False),
            "changed-account": (True, False, True),
            "churn": (False, False, False),
            "cap-inactive": (True, True, True),
        }.items():
            change = compare(self.cases[name])
            old, new = change.previous, change.current
            self.assertEqual(
                (
                    old.keys_hash == new.keys_hash,
                    old.pairs_hash == new.pairs_hash,
                    old.weights_hash == new.weights_hash,
                ),
                expected,
            )
            self.assertNotEqual(old.roster.root, new.roster.root)
        fixed = compare(self.cases["same-list"])
        moved = compare(self.cases["changed-account"])
        self.assertEqual(fixed.v1[147:], moved.v1[147:])
        self.assertNotEqual(fixed.v1[48:80], moved.v1[48:80])
        self.assertNotEqual(fixed.v2[147:], moved.v2[147:])

    def test_cap_inactive_and_refusals(self):
        t = self.cases["cap-inactive"]
        c = compare(t)
        self.assertEqual(c.v2[146], 1)
        for ce in (None, t.current.ce[:-1] + bytes(1), t.previous.ce):
            with self.assertRaises(ValueError):
                verify(t.key, c.v2, t.current.entries, t.expected, roster_ce=ce)
        for raw in (
            c.v2[:-1],
            c.v2 + bytes(1),
            c.v2[:3] + b"\3" + c.v2[4:],
            c.v2[:146] + b"\2" + c.v2[147:],
            c.v2[:116] + bytes(2) + c.v2[118:],
        ):
            with self.assertRaises(ValueError):
                decode(t.key, raw)
        with self.assertRaises(ValueError):
            decode(t.key[:-1], c.v2)
        with self.assertRaises(ValueError):
            compare(replace(t, current=replace(t.current, flags=0)))
