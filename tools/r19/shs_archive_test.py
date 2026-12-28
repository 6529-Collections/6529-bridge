"""Exercise public CE transport independently of signing and node storage."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import hx
from reader.codec import num, u
from . import native_relay as wire
from . import shs_archive as archive
from .shs_frontier import PREFIX, PREFIX_SHA
from .shs_prefix import LAYOUT


def pack(blocks):
    return b"".join(u(len(block)) + block for block in blocks)


def roster(entries):
    return {"entries": [
        dict(account=hx(account), active=active, first=first, keyId=hx(kid), pubkey=hx(key), weight=weight)
        for account, active, first, kid, key, _, weight in entries
    ]}


class Archive(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = PREFIX.read_bytes()
        cls.initial, cls.old, cls.new, frames = decode(LAYOUT, cls.reference)
        cls.blocks = [item[0] for item in frames]
        cls.states = [hx(encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), item[1]])) for item in frames]
        cls.first_vote = next(i for i, item in enumerate(frames) if item[4])

    def read(self, data, states):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "blocks.bin"
            path.write_bytes(data)
            return archive.frames(path, states)

    def test_rebuild_full_prefix_without_affine_hints(self):
        self.assertEqual(sha256(self.reference).hexdigest(), PREFIX_SHA)
        frames = self.read(pack(self.blocks), self.states)
        self.assertEqual(len(frames), 287)
        self.assertEqual(sum(len(frame[4]) for frame in frames), 209)
        self.assertTrue(all(frame[5] == [] for frame in frames))
        old, new = [archive.entries(roster(rows)) for rows in (self.old, self.new)]
        self.assertEqual(encode(LAYOUT, [self.initial, old, new, frames]), self.reference)

    def test_archive_rejects_truncation_padding_and_wrong_count(self):
        one = pack(self.blocks[:1])
        for data in (one[:7], one[:-1], one + b"\x00", one * 2, u(16385), u(0)):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                self.read(data, self.states[:1])
        for states in ([], self.states[:2], self.states + self.states[:1]):
            with self.assertRaises(ValueError):
                self.read(one, states)

    def test_words_are_the_native_commitment_at_each_height(self):
        for words in (self.states[1], self.states[0][:-2], self.states[0].upper(), hx(bytes(576))):
            with self.assertRaises(ValueError):
                self.read(pack(self.blocks[:1]), [words])
        with self.assertRaisesRegex(ValueError, "rule or height"):
            self.read(pack(self.blocks[1:2]), self.states[1:2])

    def test_parent_and_cutover_slot(self):
        second = bytearray(self.blocks[1])
        second[4 + 56] ^= 1
        with self.assertRaisesRegex(ValueError, "parent"):
            self.read(pack([self.blocks[0], second]), self.states[:2])
        first = bytearray(self.blocks[0])
        first[4 + 40:4 + 48] = u(288)
        with self.assertRaisesRegex(ValueError, "slot"):
            self.read(pack([first]), self.states[:1])

    def test_ce_header_and_body(self):
        first = self.blocks[0]
        body = 422 + 25 * num(first[322:326])
        for pos, replacement in ((0, b"\x00"), (4, b"\x00"), (322, u(9, 4)), (316, u(0, 4)),
                                 (body, b"\x00"), (body + 8, u(6, 2)), (body + 10, u(0, 4)),
                                 (body + 14, u(129, 4))):
            data = first[:pos] + replacement + first[pos + len(replacement):]
            with self.subTest(pos=pos), self.assertRaises(ValueError):
                self.read(pack([data]), self.states[:1])
        changed = first[:-1] + bytes([first[-1] ^ 1])
        with self.assertRaisesRegex(ValueError, "body commitment"):
            self.read(pack([changed]), self.states[:1])

    def test_exact_vote_count_encoding(self):
        i = self.first_vote
        blocks = self.blocks[:i + 1]
        item = bytearray(blocks[-1])
        self.assertEqual(num(item[-260:-256]), 256)
        self.assertEqual(num(item[-102:-98]), 1)
        item[-102:-98] = u(2, 4)
        blocks[-1] = item
        with self.assertRaisesRegex(ValueError, "vote length"):
            self.read(pack(blocks), self.states[:i + 1])

    def test_empty_and_invalid_bls_points(self):
        for size in (48, 96):
            for point in (bytes(size), b"\xc0" + bytes(size - 1)):
                with self.subTest(size=size), self.assertRaises(ValueError):
                    archive._affine(point)

    def test_roster_binding_and_order(self):
        for change in (dict(keyId=hx(bytes(32))), dict(pubkey=hx(self.old[1][4])),
                       dict(uncompressed=hx(self.old[1][5])), dict(weight=True), dict(active=True, first=True)):
            data = roster(self.old)
            data["entries"][0].update(change)
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                archive.entries(data)
        with self.assertRaisesRegex(ValueError, "order"):
            archive.entries(roster(self.old[::-1]))
