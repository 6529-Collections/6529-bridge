"""Offline policy controls. No signing, compiler or external fixtures needed."""

from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from eth_hash.auto import keccak

from finality.codec import h
from . import DAY, FIRST, SLOTS, _configuration, _grants, _record, _summary
from .__main__ import aggregate, arguments, unpack


class Inputs(TestCase):
    base = ["scratch", "--archive", "source.tar.gz", "--population", "export"]
    pins = ["--pin", "1000=" + "11" * 32, "--pin", "2000=" + "22" * 32,
            "--pin", "4096=" + "33" * 32]

    def test_explicit_generation_or_three_independent_pins(self):
        self.assertTrue(arguments(self.base + ["--generate-test-only"]).generate_test_only)
        pins = arguments(self.base + self.pins).pins
        self.assertEqual(aggregate(pins), aggregate(dict(reversed(list(pins.items())))))
        self.assertNotEqual(aggregate(pins), aggregate({**pins, 2000: "44" * 32}))
        for extra in ([], ["--generate"], self.pins[:-2], self.pins + self.pins[:2],
                      self.pins + ["--generate-test-only"], ["--pin", "1000=bad"]):
            with self.subTest(extra=extra), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                arguments(self.base + extra)

    def test_unknown_archive_is_rejected_before_extraction(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "input"
            path.write_bytes(b"unrecognized source")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                unpack(path, Path(work) / "output")
            self.assertFalse((Path(work) / "output").exists())


class Policy(TestCase):
    def test_day_offset_includes_domain_and_rejects_reused_position_key(self):
        network, roster, key, public = b"N" * 32, b"R" * 32, b"K" * 32, b"P" * 40
        roles = [h("StockVotes.WithheldRole.v1", network, roster, key, i) for i in (2, 3)]
        row = key + public + b"".join(roles)
        pins = _configuration(network)
        tag = h("NativeShsGrant.v1", key, FIRST, SLOTS, keccak(public), *roles)
        grant = _grants(pins, roster, [key], [row], set())
        self.assertEqual(grant, h("NativeShsDay.v1", pins.config_pin, DAY, roster, 160, 1, tag))
        self.assertNotEqual(grant, h("NativeShsDay.v1", pins.config_pin, DAY, roster, 128, 1, tag))
        with self.assertRaisesRegex(ValueError, "assignment"):
            _grants(pins, roster, [key], [row], {public})
        with self.assertRaisesRegex(ValueError, "withheld role"):
            _grants(pins, roster, [key], [key + public + roles[1] + roles[0]], set())

    def test_last_slot_policy_uses_actual_leaf_and_assigned_position(self):
        # Just the public envelope through the leaf field. No signature or private data.
        public, message = b"P" * 40, b"M" * 40
        position = (123).to_bytes(4, "big")
        leaf = (7).to_bytes(4, "big")
        prefix = position + leaf + public + message + leaf
        _record(prefix, 123, 7, public, message)
        for offset in (3, 7, 8, 48, 91):
            row = bytearray(prefix)
            row[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                _record(row, 123, 7, public, message)

    def test_disallow_inflated_active_weight_and_boolean_credit_count(self):
        expected = dict(activeWeight=2400, eligible=1)
        for change in (dict(activeWeight=2401), dict(eligible=True), dict(extra=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                _summary({**expected, **change}, expected, ())
