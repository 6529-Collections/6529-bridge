import json
import unittest

from eth_abi import decode, encode

from research.indexed.compile_lab import HERE
from research.indexed.state_machine import Step
from .trial import fixtures
from .pack20 import (
    ARGS, MAGIC, PREPARE, PRIOR, REMOVED, SIZE, dictionary, floor, follow_up, pieces,
    restore, stage, wire19,
)


class DictionaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test = json.loads((HERE / "cached.json").read_bytes())["tests"]["two"]
        steps = test["steps"]
        cls.step = Step.load(steps[1], test["latest"])
        (cls.initial, confirm), (cls.advance, cls.confirm) = map(fixtures, steps)
        cls.report = decode(['bytes', 'bytes'], confirm[4:])[0]
        cls.page = dictionary(cls.initial, cls.report)
        cls.packet = stage(cls.initial, cls.advance, cls.report)
        cls.wire = decode(ARGS, cls.packet[4:])[3]

    def test_exact_original_stage(self):
        self.assertEqual(len(self.page), REMOVED + 1 + 584)
        self.assertEqual(len(self.wire), SIZE - REMOVED)
        self.assertEqual(self.wire[:4], MAGIC)
        self.assertEqual(stage(self.initial, self.advance), self.packet)
        self.assertEqual(dictionary(self.initial), self.page)
        args = list(decode(ARGS, self.packet[4:]))
        self.assertEqual(args[0], b"")
        args[0] = self.page[-584:]
        args[3] = restore(args[3], self.page)
        self.assertEqual(self.packet[:4] + encode(ARGS, args), wire19.stage(self.advance))
        self.assertEqual(len(self.packet), 32804)
        self.assertLess(floor(self.packet), floor(wire19.stage(self.advance)))
        self.assertGreater(floor(self.packet) + floor(self.confirm), 5_000_000)

    def test_exact_prior_claim(self):
        test = json.loads((HERE / "cached.json").read_bytes())["tests"]["two"]
        previous = Step.load(test["steps"][0], test["latest"])
        self.assertEqual(b"".join(previous.claim[p:p+n] for p, n in PRIOR), self.report)
        with self.assertRaisesRegex(ValueError, "different history"):
            stage(self.initial, self.advance, self.report[:-1] + bytes([self.report[-1] ^ 1]))

    def test_all_pieces_contribute(self):
        expected = restore(self.wire, self.page)
        cursor = 4
        for start, length, offset in pieces():
            page = bytearray(self.page)
            data = bytearray(self.wire)
            if offset is None:
                data[cursor] ^= 1
                cursor += length
            else:
                page[offset] ^= 1
            changed = bytearray(expected)
            changed[start] ^= 1
            self.assertEqual(restore(data, page), changed)
        self.assertEqual(cursor, len(self.wire))

    def test_no_other_framing(self):
        for malformed in (self.wire[:-1], self.wire+b"\x00", wire19.MAGIC+self.wire[4:]):
            with self.assertRaisesRegex(ValueError, "compressed length or tag"):
                restore(malformed, self.page)
        for page in (self.page[:-1], self.page+b"\x00", b"\x01"+self.page[1:]):
            with self.assertRaisesRegex(ValueError, "dictionary page"):
                restore(self.wire, page)

    def test_different_predecessor_needs_fallback(self):
        args = list(decode(PREPARE, self.initial[4:]))
        blob = args[1][0]
        # The dictionary must be rebuilt using that call's reader bytes.
        # Flip the first network byte in the legacy literal stream.
        position = blob.index(wire19.expand(decode(ARGS, self.advance[4:])[3])[36:68])
        args[1] = [blob[:position] + bytes([blob[position] ^ 1]) + blob[position+1:]]
        changed = self.initial[:4] + encode(PREPARE, args)
        with self.assertRaisesRegex(ValueError, "different history"):
            stage(changed, self.advance, self.report)

    def test_fresh_shape(self):
        self.assertEqual(follow_up(self.step, self.advance, self.confirm), self.step)
        args = list(decode(ARGS, self.advance[4:]))
        args[-2] = args[-2][:32] + bytes(32) + args[-2][64:]
        with self.assertRaisesRegex(ValueError, "opening roots"):
            follow_up(self.step, self.advance[:4] + encode(ARGS, args), self.confirm)
        args[3] = self.wire
        with self.assertRaisesRegex(ValueError, "changed native"):
            follow_up(self.step, self.advance[:4] + encode(ARGS, args), self.confirm)
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            follow_up(self.step, self.advance, self.confirm + bytes(32))
