"""Deterministic offline coverage. No compiler, RPC or large native export is needed."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from eth_hash.auto import keccak

from finality.codec import ZERO, h, hx, number, raw, verify, word
from tools.r19 import population, scale_roster as roster, scale_vote

from . import benchmark, economics, measure, rollover, sample


class SampleTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile, cls.mixes, cls.ballots = sample.load()

    def test_independent_signature_and_draw_agreement(self):
        expected = {63: 5, 65: 4, 66: 3, 67: 1, 69: 5, 70: 0, 71: 2}
        self.assertEqual(self.ballots.keys(), expected.keys())
        for slot, row in self.ballots.items():
            with self.subTest(slot=slot):
                ballot = scale_vote.packet(self.profile, row, self.mixes[slot // 8])
                index = expected[slot]
                entry = self.profile.entries[index]
                self.assertEqual(roster.indices(self.profile, slot, ballot.seed), index.to_bytes(2, "big"))
                self.assertEqual(measure.points([entry]), ballot.points)
                self.assertEqual(ballot.participants, 1)
                self.assertEqual(h("KeyId.v1", 4, keccak(ballot.points[:48])), raw(entry["keyId"]))
                verify([entry], ballot.digest, ballot.item[-96:])

    def test_order_is_chunk_independent_and_sensitive_to_late_changes(self):
        ids = [raw(e["keyId"]) for e in self.profile.entries]
        self.assertEqual(hx(measure.order(ids)),
                         "0x6f6dc2dd0d6241785505291cfe84ca6fba67037f117ae972345fee1d77ff7ac8")
        for split in range(len(ids)+1):
            self.assertEqual(measure.order(ids), measure.order(ids[split:], measure.order(ids[:split])))
        self.assertNotEqual(measure.order(ids), measure.order(ids[:-2] + ids[-2:][::-1]))
        self.assertNotEqual(measure.order(ids), measure.order(ids[:-1] + [ZERO]))
        with self.assertRaisesRegex(ValueError, "key ID"):
            measure.order([b"short"])

    def test_bind_reuses_a_complete_matched_cache_only(self):
        profile = self.profile
        address = "0x" + "22" * 20
        info = dict(complete=word(1), roster=raw(address, 20).rjust(32, b"\0"),
                    network=profile.network, root=profile.root, size=word(profile.size),
                    next=word(profile.size), ordered=measure.order(raw(e["keyId"]) for e in profile.entries))
        lab = SimpleNamespace(addresses={roster.NAME: address, measure.NAME: "cached"},
                              call=lambda name, method: info[method], push=Mock())
        self.assertEqual(measure.bind(lab, profile), "cached")
        for field, value in (("complete", ZERO), ("next", word(1)), ("ordered", ZERO),
                             ("root", ZERO), ("network", ZERO), ("roster", ZERO)):
            saved, info[field] = info[field], value
            with self.subTest(field=field), self.assertRaises(ValueError):
                measure.bind(lab, profile)
            info[field] = saved
        lab.push.assert_not_called()

    def test_repeat_requires_exact_checked_participation(self):
        row, mix = self.ballots[63], self.mixes[7]
        item = raw(row["votes"][0]["encoded"], None)
        lab = Mock()
        lab.call.side_effect = [word(1), word(1), word(1), word(2)]
        self.assertEqual(measure.submit(lab, self.profile, row, mix), 1)
        lab.call.assert_called_with("PageVote", "checked", mix, item)
        with self.assertRaisesRegex(ValueError, "cached vote"):
            measure.submit(lab, self.profile, row, mix)
        lab.push.assert_not_called()

    def test_new_weights_and_replaced_key_have_distinct_openings(self):
        valid = rollover.changed(self.profile)
        changed = rollover.changed(self.profile, keccak(b"PageVote.sample.replacement"))
        self.assertEqual(valid.header[3:], (27, 27, 0))
        self.assertEqual(valid.header[3:], changed.header[3:])
        self.assertEqual(hx(valid.root), "0x610b4cb8661a13567245c7fadae54718bc52e2ffd570e6cbd9c181bc14e19143")
        self.assertEqual(hx(changed.root), "0xec3c62d2c8f8fdc3463b2292f7c93f11ddddb5f4442980f296391bd9085f4238")
        for i, e in enumerate(self.profile.entries):
            self.assertEqual(valid.row(i)[:64], raw(e["keyId"]) + raw(e["account"]))
            self.assertEqual(population.entry(valid.row(i))[2:], (2+i, 2))
        with self.assertRaisesRegex(ValueError, "new key"):
            rollover.changed(self.profile, valid.row(0)[:32])


class WeightedTreeTests(TestCase):
    def test_prove_each_1024_row_segment_including_odd_tails(self):
        for size in (1024, 1025, 11_781, 13_796):
            with self.subTest(size=size):
                data = b"".join(word(i+1) + word(i+2) + (2+i%7).to_bytes(8, "big") + b"\2" for i in range(size))
                view = rollover.weighted(data)
                pieces = list(rollover.segments(view))
                self.assertEqual(len(pieces), (size + 1023) // 1024)
                self.assertEqual(b"".join(rows for _, rows, _ in pieces), data)
                for start, rows, path in pieces:
                    top, weight = population.roster(rollover.DAY, rows).header[2:4]
                    # Reconnect the independently computed reference subtree.
                    width, index, pos = len(pieces), start // 1024, 0
                    while width > 1:
                        if (index ^ 1) < width:
                            peer, total = path[pos:pos+32], number(path[pos+32:pos+40])
                            left, right = (top, weight), (peer, total)
                            if index % 2:
                                left, right = right, left
                            top = h("MerkleSumNode.v1", *left, *right)
                            weight += total
                            pos += 40
                        width, index = (width + 1) // 2, index // 2
                    self.assertEqual(pos, len(path))
                    self.assertEqual(view.root, h("ChainRosterRoot.v1", 20747, size, top, weight, weight, 0))

    def test_flags_order_weights_and_size_are_checked(self):
        a = word(1) + word(3) + (2).to_bytes(8, "big") + b"\2"
        b = word(2) + word(3) + (2**64-1).to_bytes(8, "big") + b"\2"
        for data in (b"", a[:-1], a + a, b + a, a[:-1] + b"\1", a[:64] + bytes(8) + b"\2", a + b,
                     a * (roster.LIMIT+1)):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                rollover.weighted(data)


class CostTests(TestCase):
    def test_comparison_pin_covers_order_and_billable_inputs_only(self):
        a = dict(action="PageVote.verify", calldata=hx(word(1)), gas=100, size=42)
        b = dict(action="UnitVote.verify", calldata=hx(word(2)), gas=200, size=54)
        digest = benchmark.fingerprint([a, b])
        self.assertEqual(benchmark.fingerprint([dict(a, simulationMs=70.3), b]), digest)
        self.assertNotEqual(benchmark.fingerprint([b, a]), digest)
        for key, value in b.items():
            with self.subTest(key=key):
                self.assertNotEqual(benchmark.fingerprint([{**a, key: value}, b]), digest)

    def test_checkpoint_schedules_include_one_setup_and_one_boundary_duty(self):
        result = economics.project((1_663_727, 32_338_967, 28_744_586),
                                   (42_345_999, 11_084_678, 9_852_426))
        self.assertEqual((result["spacedBreakEven"], result["consecutiveBreakEven"]), (2, 3))
        self.assertEqual([v["checkpoints"] for v in result["spaced"]], [1, 4, 12, 24, 96])
        self.assertEqual([v["saving"] for v in result["spaced"]],
                         [-19_427_983, 44_334_884, 214_369_196, 469_420_664, 1_999_729_472])
        self.assertEqual(result["continuous"], dict(checkpoints=360, ballots=2881, baseline=10_353_309_068,
                                                     cached=3_590_451_611, saving=6_762_857_457))

    def test_no_payback_and_exact_tie(self):
        result = economics.project((5, 20, 15), (10, 22, 15))
        self.assertIsNone(result["spacedBreakEven"])
        self.assertIsNone(result["consecutiveBreakEven"])
        result = economics.project((5, 20, 15), (10, 15, 12))
        self.assertEqual((result["spacedBreakEven"], result["consecutiveBreakEven"]), (1, 1))
