"""Offline fixture and submission checks. No RPC or external signing."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h, hx, word
from . import native_fixture, scale_roster, scale_vote
from .native_relay_test import export_roster
from .sepolia import ROOT


class NativePacket(TestCase):
    @classmethod
    def setUpClass(cls):
        # This six-key Rule 1 history contains seven single-member aggregates.
        # The scale trials have nine multi-member aggregates and one omission.
        data = (ROOT / "fixtures/r19/native-votes.abi").read_bytes()
        start, entries, _, cls.frames, _ = decode(native_fixture.TYPES, data)
        roster = export_roster(20746, entries)
        root, packed, levels = scale_roster.tree(roster["entries"])
        cls.profile = scale_roster.Profile(start[-1][0], root, roster, packed, levels)

    def sample(self, slot):
        block, _, _, _, affine, _ = next(f for f in self.frames if int.from_bytes(f[0][44:52], "big") == slot + 1)
        item = block[-256:]
        self.assertEqual(int.from_bytes(item[:8], "big"), slot)
        # End of epoch E-2, last word of BlockContext. Epochs 5 and 6 precede the gap.
        prior = self.frames[(slot // 8 - 1) * 8 - 2][0]
        body = prior[422 + 25 * int.from_bytes(prior[322:326], "big"):]
        seed = body[114:146]
        indices = scale_roster.duty(self.profile, slot, seed)
        source = int.from_bytes(item[40:48], "big")
        digest = h("ChainVote.v1", self.profile.network, slot, item[8:40], source, item[48:80],
                   slot // 8, item[88:120], self.profile.root)
        vote = dict(slot=slot, day=20746, head=hx(item[8:40]), sourceEpoch=source, sourceRoot=hx(item[48:80]),
                    targetEpoch=slot // 8, targetRoot=hx(item[88:120]), rosterRoot=hx(self.profile.root),
                    committees=1, counts=[1], committeeIndices=indices, keyIndices=indices,
                    keyIds=[self.profile.entries[i]["keyId"] for i in indices], digest=hx(digest),
                    signature=hx(item[-96:]), uncompressed=hx(affine[0]), encoded=hx(item))
        return seed, dict(network=hx(self.profile.network), rule=1, day=20746, slot=slot + 1, votes=[vote])

    def test_signed_native_items_straddle_epoch_boundary(self):
        for slot, index in ((63, 5), (65, 4), (66, 3), (67, 1), (69, 5), (70, 0), (71, 2)):
            seed, row = self.sample(slot)
            packet = scale_vote.packet(self.profile, row, seed)
            self.assertEqual((packet.slot, packet.participants, len(packet.item)), (slot, 1, 256))
            self.assertEqual(h("KeyId.v1", 4, keccak(packet.points[:48])).hex(),
                             self.profile.entries[index]["keyId"][2:])
            self.assertEqual(packet, scale_vote.packet(self.profile, row, hx(seed)))

    def test_bound_to_seed_layout_and_ordered_key(self):
        seed, row = self.sample(63)
        vote, = row["votes"]
        for changes in (dict(counts=[0]), dict(counts=[2]), dict(counts=[65536]), dict(committees=3),
                        dict(keyIds=[]), dict(committeeIndices=[0]), dict(targetEpoch=8), dict(digest=hx(bytes(32))),
                        dict(encoded=vote["encoded"] + "00"), dict(uncompressed=hx(bytes(191)))):
            with self.subTest(fields=tuple(changes)), self.assertRaises(ValueError):
                scale_vote.packet(self.profile, dict(row, votes=[dict(vote, **changes)]), seed)
        with self.assertRaisesRegex(ValueError, "bad duty seed"):
            scale_vote.packet(self.profile, row, seed[:-1])
        with self.assertRaisesRegex(ValueError, "wrong duty"):
            scale_vote.packet(self.profile, row, self.sample(65)[0])

    def test_count_two_changes_wire_but_counts_one_participant(self):
        # Structural exercise only. Solidity also checks that the actual signature
        # matches the requested multiplicity before making any result available.
        seed, row = self.sample(63)
        doubled = deepcopy(row)
        vote, = doubled["votes"]
        vote["counts"] = [2]
        item = bytearray.fromhex(vote["encoded"][2:])
        item[159] = 2
        vote["encoded"] = hx(item)
        packet = scale_vote.packet(self.profile, doubled, seed)
        self.assertEqual(packet.participants, 1)
        self.assertNotEqual(packet.item, scale_vote.packet(self.profile, row, seed).item)


class SliceTransport(TestCase):
    """Opaque synthetic payloads check continuation on a short tail, without EVM execution."""

    def test_resume_last_two_slices_then_read_without_resubmitting(self):
        ballot = scale_vote.Packet(65, word(1), b"wire", bytes(144*401), bytes(192), word(2), 400)
        self.addresses = {scale_vote.NAME: "local"}
        self.receipts = []
        self.position = 200
        self.done = False

        def call(name, method, seed, item):
            self.assertEqual((name, seed, item), (scale_vote.NAME, ballot.seed, ballot.item))
            if method == "progress":
                return word(self.position) + word(int(self.done))
            self.assertTrue(self.done)
            self.assertEqual(method, "checked")
            return word(400)

        def push(name, method, seed, item, *args, seat, preview):
            self.assertNotEqual(seat, preview)
            self.receipts.append(dict(method=method))
            if method == "prepare":
                offset, points = args
                self.assertEqual(offset, self.position)
                end = min(401, offset + 200)
                self.assertEqual(len(points), (end-offset)*144)
                self.position = end
                return word(end), []
            self.assertEqual((method, self.position, args), ("verify", 401, (ballot.affine,)))
            self.done = True
            topics = [scale_vote.VERIFIED, hx(seed), hx(keccak(item)), hx(ballot.digest)]
            return word(400), [dict(address="local", topics=topics, data=hx(word(400)))]

        self.call, self.push = call, push
        with patch.object(scale_vote, "packet", return_value=ballot):
            for _ in range(2):
                self.assertEqual(scale_vote.submit(self, None, None, ballot.seed), 400)
        self.assertEqual([r["method"] for r in self.receipts], ["prepare", "prepare", "verify"])
        self.assertEqual([r["keys"] for r in self.receipts[:2]], [200, 1])
