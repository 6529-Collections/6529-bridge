"""Offline controls. Framing bytes are never treated as valid signatures."""

from unittest import TestCase

from eth_hash.auto import keccak

from finality.codec import hx
from reader.codec import u
from research.r20_wide_input import source as wide
from tools.r19.scale_roster import permutation

from .__main__ import account_digest
from .frames import aggregate, sections
from .source import (
    PROFILE_1024,
    SEAL_1024,
    account_order,
    committee,
    large_json,
    mask,
    pins,
    trial_for,
    width,
)


def raw_vote(n):
    return u(5759) + bytes(144) + u(1, 2) + u(n, 4) + u(1, 2) * n + bytes(96)


def section(tag, *items):
    return (
        u(tag, 2)
        + u(len(items), 4)
        + b"".join(u(len(item), 4) + item for item in items)
    )


class Controls(TestCase):
    def test_only_expected_sizes(self):
        for n in (64, 128, 255, 257, 512, 1023, 1025, 2048, 1024.0):
            with self.assertRaisesRegex(ValueError, "unsupported roster size"):
                width(n)

    def test_no_implicit_pin(self):
        self.assertEqual(trial_for(pins(256)["closed"]), (256, wide.pins(256)))
        for digest in (None, "", pins(256)["blocks"], wide.pins(64)["closed"]):
            with self.assertRaisesRegex(ValueError, "unrecognized trial seal"):
                trial_for(digest)
        if PROFILE_1024 is None:
            with self.assertRaisesRegex(ValueError, "bootstrap not pinned"):
                pins(1024)
        elif SEAL_1024 is None:
            self.assertNotIn("blocks", pins(1024))
            self.assertNotIn("closed", pins(1024))
        else:
            self.assertEqual(trial_for(pins(1024)["closed"]), (1024, pins(1024)))

    def test_larger_native_exports(self):
        data = b" " * 5_000_001 + b"[]"
        self.assertEqual(large_json(data, 1024, 8192), [])
        with self.assertRaisesRegex(ValueError, "replay size"):
            large_json(data, 256, 8192)
        with self.assertRaisesRegex(ValueError, "oversize"):
            large_json(data + data, 1024, 8192)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            large_json(b'{"nested":{"index":3,"index":3}}', 1024, 8192)

    def test_stable_accounts_above_one_byte(self):
        rows = [(u(i % 4),) for i in range(1024)]
        expected = tuple(i for k in range(4) for i in range(k, 1024, 4))
        self.assertEqual(account_order(rows), expected)
        raw = b"".join(i.to_bytes(2, "big") for i in expected)
        self.assertEqual(account_digest(rows), hx(keccak(raw)))

    def test_eight_committees(self):
        network, mix = bytes(range(32)), bytes(range(32, 64))
        for seats in (256, 1024):
            for epoch in (0, 36, 359, 719, 760):
                groups = committee(network, epoch, mix, seats)
                prior = [i for g in groups[:7] for i in g]
                self.assertEqual(len(set(prior)), 7 * seats // 8)
                order = tuple(i for group in groups for i in group)
                self.assertEqual(sorted(order), list(range(seats)))
                if epoch < 360:
                    self.assertEqual(order, permutation(network, seats, epoch, mix))
                if seats == 256:
                    self.assertEqual(groups, wide.committee(network, epoch, mix, seats))

    def test_all_mask_words(self):
        for i in (0, 7, 8, 63, 64, 255, 256, 511, 512, 767, 768, 1023):
            raw = bytearray(128)
            raw[i // 8] = 1 << (i % 8)
            self.assertEqual(mask(u(128, 4) + raw, 1024), 1 << i)
        for raw in (
            u(32, 4) + bytes(32),
            u(128, 4) + bytes(127),
            u(127, 4) + bytes(128),
        ):
            with self.assertRaisesRegex(ValueError, "participation framing"):
                mask(raw, 1024)

    def test_one_full_group(self):
        self.assertIsNone(aggregate(None, 1, 128))
        v = raw_vote(128)
        self.assertEqual(len(v), 510)
        self.assertEqual(aggregate(v, 5760, 128), v)
        changed = v[:158] + u(0, 2) + u(2, 2) + v[162:]
        for invalid in (
            None,
            raw_vote(32),
            raw_vote(127),
            raw_vote(129),
            changed,
            v[:-1],
        ):
            with self.assertRaises(ValueError):
                aggregate(invalid, 5760, 128)
        with self.assertRaises(ValueError):
            aggregate(v, 5761, 128)

    def test_section_order_and_count(self):
        v = raw_vote(128)
        context = section(1, bytes(128))
        vote = section(3, v)
        prefix = bytes.fromhex("41020001") + u(2, 4)
        self.assertEqual(list(sections(prefix + context + vote))[-1], (3, [v]))
        for wrong in (
            context + vote + b"!",
            context + vote[:-1],
            context + section(3, v, v),
            vote + context,
            context + section(6, v),
        ):
            with self.assertRaises(ValueError):
                list(sections(prefix + wrong))
