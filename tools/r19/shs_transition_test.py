"""Native dispatch tests. Synthetic assignment rows are public stand-ins."""

from dataclasses import replace
from hashlib import sha256
from unittest import TestCase

from eth_abi import decode, encode
from eth_hash.auto import keccak

from identity.verify import member
from reader.codec import check
from . import native_relay as wire
from . import shs_transition as t
from .native_fixture import TYPES
from .shs_duty_fixture import WIRE
from .shs_fixture import OPENINGS, tagged
from .shs_frames import BUNDLE, NIC
from .shs_prefix import ANCHOR, HEAD, LAYOUT
from .state_migration import FIXTURE
from .validator_window import FINALITY


def word(i):
    return i.to_bytes(32, "big")


def keys(n):
    return tuple(bytes([n + i]) * 40 for i in range(3))


def block(pins, slot):
    era = pins.at(slot)
    return t.Block(pins.bootstrap, pins.network, slot, era.rule, era.root)


def candidate(old, cutover=288):
    binding = t.Binding(old.network, old.activation, old.eras[-1].root, cutover, 1, 1)
    return replace(old, binding=binding, config_pin=binding.commitment())


def vote_fields(item):
    def point(offset):
        return t.Point(int.from_bytes(item[offset:offset + 8], "big"), item[offset + 8:offset + 40])
    return t.VoteFields(item[8:40], point(40), point(80), item[120:152])


class PrefixTest(TestCase):
    verifier = None

    @classmethod
    def setUpClass(cls):
        data = (FIXTURE.parent / "shs/prefix.abi").read_bytes()
        check(sha256(data).hexdigest() == "1347ecc8cf5b4313d4d1219dae38976f641b8ecf8d5fd94a875923e3d0d829f6",
              "different prefix")
        initial, cls.old, cls.new, frames = decode(LAYOUT, data)
        check(wire.pin(initial) == ANCHOR and len(frames) == 287, "wrong starting point")
        cls.previous_root, cls.next_root = frames[-1][1][11:13]
        check(frames[263][1][12:14] == (cls.next_root, 288), "missing incoming roster")
        cls.justified = t.Point(34, frames[272][0][60:92])
        cls.target = frames[280][0][60:92]
        b = t.Binding(initial[-1][0], initial[1], initial[4][-1], 288, 1, 1)
        cfg = bytes.fromhex("f531f09d04e4d6dd15c6c9171a669a416c42fecbe6b8fc5352cc06b2b415e53b")
        eras = tuple(t.Era(i + 1, root, i * 288, 2) for i, root in enumerate(initial[4]))
        cls.pins = t.Pins(ANCHOR, b.network, b.activation, initial[-1][3], 300000, 8, eras, 18 * 288, b, cfg)
        data = (FIXTURE.parent / "shs/trial-01.abi").read_bytes()
        check(sha256(data).hexdigest() == "b79dc735292f9de642279df17b40f6c09da9f0c40028232ad908d918f91d8ab8",
              "different enrollment")
        config, (day, root, grants), _ = decode(OPENINGS, data)
        check(b == config and root == cls.next_root and day == 20747, "wrong enrollment")
        ids = tuple(e[3] for e in cls.new)
        pin = bytes.fromhex("1d3135ac3109b27d2a9becf2748c6c3fc386078da89912a62090dc9e98f2312b")
        cls.day = t.Day(day, root, ids, tuple(t.Grant(*row) for row in grants), pin)
        cls.book = t.Enrollment(cls.pins, (cls.day,))

    def frame_inputs(self):
        """Derive native duty fields from the separate frozen frame bundle.

        This checks correspondence to committed records. The native verifier
        still has to establish the complete header, draw and finality rules.
        """
        data = (FIXTURE.parent / "shs/suffix-01.abi").read_bytes()
        self.assertEqual(sha256(data).hexdigest(),
                         "bc0ad9dabad3245bfc006f857675b1043c48089df955cc426dbc565104bc019c")
        _, _, frames, claim = decode(BUNDLE, data)
        self.assertEqual(len(frames), 41)
        inputs, roots, votes, finalized = {}, {}, {}, {}
        for slot, (state, proposer, _, proposal, randao, voter, vote, proof) in enumerate(frames, 288):
            self.assertEqual((state[0], state[2], state[4], state[11], state[-1]),
                             (self.pins.network, slot, slot // 8, self.next_root, self.pins.at(slot).root))
            packed = encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), state])
            words = tuple(packed[i:i+32] for i in range(0, len(packed), 32))
            fields = proof[6:38]
            root = tagged("6529.BlockRoot.v1", ["uint16", "bytes32", "bytes32"], [1, keccak(packed), fields])
            roots[slot] = root
            f = member("0x" + proof.hex(), fields, words, FINALITY)
            self.assertEqual(len(f), 145)
            source = t.Point(int.from_bytes(f[41:49], "big"), f[49:81])
            target = t.Point(slot // 8, roots[slot - slot % 8])
            votes[slot] = t.VoteFields(root, source, target, self.next_root)
            finalized[slot] = t.Point(int.from_bytes(f[81:89], "big"), f[89:121])
            inputs["proposal", slot] = proposer, proposal, dict(block_root=root)
            inputs["randao", slot] = proposer, randao, {}
            if vote:
                inputs["vote", slot - 1] = voter, vote, dict(vote_slot=slot - 1, vote=votes[slot - 1])
            if slot == 296:
                nic = member("0x" + claim.hex(), fields, words, NIC)
                self.assertEqual(nic, (36).to_bytes(16, "big") + (1).to_bytes(8, "big"))
        self.assertEqual(finalized[312], t.Point(37, roots[296]))
        self.assertEqual(finalized[328], t.Point(39, roots[312]))
        return inputs

    def test_signed_duty_export(self):
        """Check all Ethereum inputs against the prefix and the separate enrollment."""
        data = (FIXTURE.parent / "shs/duties.abi").read_bytes()
        self.assertEqual(sha256(data).hexdigest(),
                         "2549f2f33bf3daf1e85ae616cab6f8ad7bd2dd7e631c05aecc81c68cf235f12e")
        config, days, rows = decode(WIRE, data)
        self.assertEqual(config, self.pins.binding)
        self.assertEqual(days, ((self.day.number, self.next_root, self.day.grants),))
        self.assertEqual(len(rows), 111)
        inputs = self.frame_inputs()
        used, votes = set(), {}
        for number, slot, included, index, key_id, digest, leaf, message, signature in rows:
            role = {1: "vote", 2: "proposal", 3: "randao"}[number]
            b = block(self.pins, included)
            self.assertEqual(included, slot + (role == "vote"))
            expected_index, expected_signature, opts = inputs.pop((role, slot))
            self.assertEqual((index, signature), (expected_index, expected_signature))
            req = self.book.prepare(b, role, index, key_id, **opts)
            pins = dict(vote_slot=slot, vote_roster=self.next_root) if role == "vote" else {}
            self.assertEqual(req, self.book.for_digest(b, role, index, key_id, digest, **pins))
            self.assertEqual((req.message, req.leaf), (message, leaf))
            self.assertEqual((len(signature), int.from_bytes(signature[:4], "big")), (2264, leaf))
            self.assertNotIn((req.key, leaf), used)
            used.add((req.key, leaf))
            if role == "vote":
                votes.setdefault(slot // 8, set()).add(index)
            if self.verifier is not None:
                t.verify_shs(req, signature, self.verifier.verify)
        self.assertEqual(inputs, {})
        all_indices = set(range(len(self.new)))
        self.assertEqual(votes, {i: all_indices - {3} if i == 38 else all_indices for i in range(36, 41)})
        self.assertEqual(sum(self.new[i][6] for i in votes[38]), 96749)

    def test_each_enrolled_key_has_its_original_range(self):
        for index, grant in enumerate(self.day.grants):
            for slot in (288, 351):
                b = block(self.pins, slot)
                req = self.book.prepare(b, "randao", index, grant.key_id)
                self.assertEqual((req.key, req.leaf), (grant.keys[2], slot - 288))
            with self.assertRaisesRegex(ValueError, "key range"):
                self.book.prepare(block(self.pins, 352), "randao", index, grant.key_id)

    def test_only_the_inflight_vote_is_reused(self):
        data = (FIXTURE.parent / "shs/bls-control.abi").read_bytes()
        self.assertEqual(sha256(data).hexdigest(),
                         "54a5e897e8529430c009883a620f8f006cd0a9642e7acd72b4a5259091e7a54a")
        historical, item = decode([wire.FRAME, "bytes"], data)
        self.assertIn(item, historical[0])
        fields = vote_fields(item)
        self.assertEqual((fields.head, fields.roster_root), (HEAD, self.previous_root))
        p = self.pins
        b = block(p, 288)
        self.assertEqual(p.select(b, "proposal").format, t.SHS.proposal)
        self.assertEqual(p.select(b, "randao").format, t.SHS.randao)
        duty = p.select(b, "vote", vote_slot=int.from_bytes(item[:8], "big"))
        self.assertEqual((duty.slot, duty.format), (287, t.RELEASED.vote))
        digest = t.native_digest(duty, vote=fields)
        self.assertEqual(digest.hex(), "d8573428d9196a265a607b58b0890fdd40de3bed183768058fdc6c2d28e66b97")
        # Prior participation and draw from the native prefix replay.
        prior = frozenset((35, i) for i in (0, 1, 2, 3, 5))
        row = self.old[4]
        count = int.from_bytes(item[158:160], "big")
        verified = t.verify_bls(p, b, "vote", [(row[3], row[4], count)], item[-96:], vote_slot=287, vote=fields)
        self.assertEqual(verified, digest)
        with self.assertRaisesRegex(ValueError, "SHS duty"):
            t.verify_bls(p, b, "proposal", [(row[3], row[4], 1)], item[-96:], block_root=HEAD)
        with self.assertRaisesRegex(ValueError, "BLS signature rejected"):
            t.verify_bls(p, b, "vote", [(row[3], row[4], count + 1)], item[-96:], vote_slot=287, vote=fields)
        voter = t.Member(4, row[3], duty.format.public_key, row[1], row[2], row[6])
        vote = t.CheckedVote(duty, verified, fields, ((row[3], count),))
        view = t.View(287, self.previous_root, (voter,), True, self.target, self.justified)
        result = t.include(p, b, prior, [(vote, view)])
        self.assertEqual((result.bits - prior, result.previous_weight, result.current_weight), ({(35, 4)}, 1, 0))


class TransitionTest(TestCase):
    @classmethod
    def setUpClass(cls):
        initial, old, new, frames, _ = decode(TYPES, FIXTURE.read_bytes())
        cls.old = t.released(initial)
        cls.pins = candidate(cls.old)
        cls.boundary = block(cls.pins, 288)
        signed, fields, *_ = frames[286]
        cls.signed = signed
        cls.proposer = next(e for e in new if e[3] == signed[92:124])
        assert fields[2] == 287 and int.from_bytes(signed[44:52], "big") == 288
        cls.root = bytes.fromhex("79df4781fc9042580f3c2c2bdcda32b92a01c277b5fcd5a7337b6286870eb2b3")
        item = signed[-256:]
        cls.fields = vote_fields(item)
        assert int.from_bytes(item[:8], "big") == 287
        cls.kid = old[1][3]
        assert new[1][3] == cls.kid
        cls.new_root = fields[11]
        cls.new_ids = tuple(e[3] for e in new)
        cls.rows = tuple(t.Grant(k, 288, 288, keys(3 * i + 1)) for i, k in enumerate(cls.new_ids))
        cls.before = t.Member(1, cls.kid, t.RELEASED.vote.public_key, old[1][1], old[1][2], old[1][6])
        cls.after = t.Member(1, cls.kid, t.SHS.vote.public_key, new[1][1], new[1][2], new[1][6])

    def day(self, rows=None, number=20747):
        grants = self.rows if rows is None else rows
        commitment = t.grant_commitment(self.pins.config_pin, number, self.new_root, grants)
        return t.Day(number, self.new_root, self.new_ids, grants, commitment)

    def item(self, *, slot=287, inclusion=288, count=1, pins=None):
        pins = pins or self.pins
        duty = pins.select(block(pins, inclusion), "vote", vote_slot=slot)
        if slot == 287:
            f, m = self.fields, self.before
        else:
            f = t.VoteFields(word(7), self.fields.target, t.Point(duty.epoch, word(8)), self.new_root)
            m = self.after
        vote = t.CheckedVote(duty, t.native_digest(duty, vote=f), f, ((m.key_id, count),))
        return vote, t.View(slot, f.roster_root, (m,), True, f.target.root, f.source)

    def test_released_native_digests(self):
        p, b = self.old, self.boundary
        proposal = t.native_digest(p.select(b, "proposal"), block_root=self.root)
        randao = t.native_digest(p.select(b, "randao"))
        vote, view = self.item(pins=p)
        self.assertEqual(proposal.hex(), "395712d905ceb5c56130686964305965c97498b69c62f5e14daeab878c2785f2")
        self.assertEqual(randao.hex(), "f6fe5948b627cc7dccb3e86d0509193b064693bfe7a88d4cea14db8d900506e9")
        self.assertEqual(vote.digest.hex(), "4ba5098d2c3ac2c05ebcbc802cd377ab422c3c95893aea44d49d3be98f44f000")
        signers = [(self.proposer[3], self.proposer[4], 1)]
        end = 422 + 25 * int.from_bytes(self.signed[322:326], "big")
        self.assertEqual(t.verify_bls(p, b, "proposal", signers, self.signed[end-96:end], block_root=self.root),
                         proposal)
        self.assertEqual(t.verify_bls(p, b, "randao", signers, self.signed[124:220]), randao)
        out = t.include(p, b, set(), [(vote, view)])
        self.assertEqual((out.first, out.previous_weight, out.current_weight), (((35, 1),), 1, 0))

    def test_released_and_candidate_profiles_are_distinct(self):
        b = self.boundary
        self.assertEqual(self.old.select(b, "proposal").format, t.RELEASED.proposal)
        self.assertEqual(self.pins.select(b, "proposal").format, t.SHS.proposal)
        self.assertEqual(self.pins.select(b, "randao").signing_time, 36)
        self.assertEqual(self.pins.select(b, "vote", vote_slot=287).format, t.RELEASED.vote)
        self.assertEqual(self.pins.select(block(self.pins, 289), "vote", vote_slot=288).format, t.SHS.vote)
        self.assertEqual(self.pins.select(block(self.pins, 287), "randao").format, t.RELEASED.randao)
        with self.assertRaisesRegex(ValueError, "signing duty"):
            self.pins.match(b, "proposal", self.old.select(b, "proposal"))

    def test_delayed_vote_keeps_old_key_and_leaf_across_rotation(self):
        next_rows = tuple(g._replace(first_slot=576, keys=keys(40 + i * 3))
                          for i, g in enumerate(self.rows))
        e = t.Enrollment(self.pins, (self.day(), self.day(next_rows, 20748)))
        b = block(self.pins, 577)
        previous = e.for_digest(b, "vote", 1, self.kid, word(1), vote_slot=575, vote_roster=self.new_root)
        current = e.for_digest(b, "vote", 1, self.kid, word(2), vote_slot=576, vote_roster=self.new_root)
        self.assertEqual((previous.key, previous.leaf), (self.rows[1].keys[0], 287))
        self.assertEqual((current.key, current.leaf), (next_rows[1].keys[0], 0))
        with self.assertRaisesRegex(ValueError, "voting roster"):
            e.for_digest(b, "vote", 1, self.kid, word(1), vote_slot=575, vote_roster=word(2))

    def test_inclusion_and_signing_context_are_pinned(self):
        p, b = self.pins, self.boundary
        for edit in (dict(bootstrap=word(2)), dict(network=word(3)), dict(rule=1),
                     dict(schedule_root=p.eras[-1].root), dict(slot=p.end_slot)):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                p.select(b._replace(**edit), "proposal")
        observed = p.select(b, "randao")
        for edit in (dict(slot=289), dict(epoch=37), dict(role="vote"), dict(config_pin=None),
                     dict(format=t.SHS.proposal), dict(format=t.RELEASED.randao)):
            with self.subTest(edit=edit), self.assertRaisesRegex(ValueError, "signing duty"):
                p.match(b, "randao", observed._replace(**edit))
        for role, slot in (("proposal", 287), ("randao", 287), ("vote", None), ("other", None)):
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "role"):
                p.select(b, role, vote_slot=slot)

    def test_full_release_and_test_network_are_pinned(self):
        cfg = self.pins.binding
        for edit in (dict(network=t.CHAIN_1), dict(activation=word(3)), dict(suite_id=2),
                     dict(domain_version=2), dict(full_schedule=self.pins.eras[0].root)):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                altered = cfg._replace(**edit)
                replace(self.pins, binding=altered, config_pin=altered.commitment())
        with self.assertRaises(ValueError):
            replace(self.pins, config_pin=None)
        for slot in (0, 1, 8, 287, 289, self.pins.end_slot):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                candidate(self.old, slot)

    def test_last_inflight_vote_and_expiry(self):
        self.pins.select(block(self.pins, 295), "vote", vote_slot=287)
        for slot, at in ((0, 1), (287, 296), (288, 288), (289, 288)):
            with self.subTest(slot=slot, at=at), self.assertRaises(ValueError):
                self.pins.select(block(self.pins, at), "vote", vote_slot=slot)

    def test_inclusion_window_comes_from_block_even_for_a_prior_rule(self):
        eras = (self.old.eras[0], t.Era(1, word(3), 288, 3))
        p = candidate(replace(self.old, bootstrap=word(2), eras=eras, end_slot=576))
        with self.assertRaisesRegex(ValueError, "configuration pin"):
            replace(p, config_pin=self.pins.config_pin)
        pair = self.item(inclusion=303, pins=p)
        out = t.include(p, block(p, 303), set(), [pair])
        self.assertEqual((out.first, out.previous_weight, out.current_weight), (((35, 1),), 0, 0))
        with self.assertRaisesRegex(ValueError, "window"):
            p.select(block(p, 304), "vote", vote_slot=287)

    def test_old_weight_once_and_new_weight_once(self):
        pairs = [self.item(inclusion=289, count=3), self.item(slot=288, inclusion=289)]
        out = t.include(self.pins, block(self.pins, 289), set(), pairs)
        self.assertEqual((out.first, out.previous_weight, out.current_weight), (((35, 1), (36, 1)), 1, 16715))
        repeat = t.include(self.pins, block(self.pins, 290), out.bits, pairs)
        self.assertEqual((repeat.first, repeat.previous_weight, repeat.current_weight), ((), 0, 0))

    def test_no_second_chance_for_zero_credit(self):
        vote, view = self.item()
        for change in (dict(checkpoint=None), dict(checkpoint=word(1)), dict(justified=t.Point(34, word(2))),
                       dict(members=(self.before._replace(active=False),)),
                       dict(members=(self.before._replace(active=False, first_day=True),))):
            with self.subTest(change=change):
                first = t.include(self.pins, self.boundary, set(), [(vote, view._replace(**change))])
                self.assertEqual((first.first, first.previous_weight), (((35, 1),), 0))
                second = t.include(self.pins, block(self.pins, 289), first.bits, [(vote, view)])
                self.assertEqual((second.first, second.previous_weight), ((), 0))

    def test_order_is_the_signed_body_order(self):
        vote, view = self.item()
        other = vote.fields._replace(target=t.Point(35, word(20)))
        changed = vote._replace(fields=other, digest=t.native_digest(vote.duty, vote=other))
        for votes, weight in (((changed, vote), 0), ((vote, changed), 1)):
            result = t.include(self.pins, self.boundary, set(), [(v, view) for v in votes])
            self.assertEqual((result.first, result.previous_weight), (((35, 1),), weight))

    def test_bad_item_never_changes_prior_participation(self):
        vote, view = self.item()
        bits = {(34, 5)}
        for pair in ((vote, view), (vote, view._replace(day_open=False)), (vote, view._replace(roster_root=word(2))),
                     (vote._replace(digest=word(1)), view), (vote, view._replace(members=(self.after,)))):
            with self.assertRaises(ValueError):
                t.include(self.pins, self.boundary, bits, [(vote, view), pair])
            self.assertEqual(bits, {(34, 5)})
        for signers in ((), ((word(1), 1),), ((self.kid, 0),)):
            with self.assertRaises(ValueError):
                t.include(self.pins, self.boundary, bits, [(vote._replace(signers=signers), view)])
        with self.assertRaisesRegex(ValueError, "signing key"):
            t.include(self.pins, self.boundary, bits, [(vote, view._replace(members=(self.after,)))])

    def test_switch_selects_distinct_keys_and_raw_leaf(self):
        e = t.Enrollment(self.pins, (self.day(),))
        v = self.item(slot=288, inclusion=289)[0]
        vote = e.prepare(block(self.pins, 289), "vote", 1, self.kid, vote_slot=288, vote=v.fields)
        proposal = e.prepare(self.boundary, "proposal", 1, self.kid, block_root=self.root)
        reveal = e.prepare(self.boundary, "randao", 1, self.kid)
        self.assertEqual((vote.key, proposal.key, reveal.key), self.rows[1].keys)
        for req in (vote, proposal, reveal):
            self.assertEqual((len(req.message), req.message[:8], req.leaf), (40, b"6529SHS1", 0))
        later = e.prepare(block(self.pins, 289), "randao", 1, self.kid)
        self.assertNotEqual(reveal.message, later.message)
        self.assertEqual(later.leaf, 1)
        with self.assertRaisesRegex(ValueError, "BLS duty"):
            e.prepare(self.boundary, "vote", 1, self.kid, vote_slot=287, vote=self.fields)
        with self.assertRaisesRegex(ValueError, "signer"):
            e.prepare(self.boundary, "randao", 0, self.kid)

    def test_missing_or_exhausted_slot_has_no_fallback(self):
        rows = (self.rows[0]._replace(first_slot=289, slot_count=1), *self.rows[1:])
        e = t.Enrollment(self.pins, (self.day(rows),))
        self.assertEqual(e.prepare(block(self.pins, 289), "randao", 0, rows[0].key_id).leaf, 0)
        for slot in (288, 290):
            with self.assertRaisesRegex(ValueError, "outside key range"):
                e.prepare(block(self.pins, slot), "randao", 0, rows[0].key_id)
        for edit in (dict(first_slot=2**64 - 1), dict(slot_count=0), dict(slot_count=2**32 + 1)):
            with self.assertRaises(ValueError):
                self.rows[0]._replace(**edit).commitment()

    def test_missing_reordered_or_reassigned_grants(self):
        day = self.day()
        reused = self.rows[0]._replace(keys=self.rows[1].keys)
        for bad in (self.day(self.rows[:-1]), self.day(self.rows[::-1]),
                    self.day((reused, *self.rows[1:])), self.day(number=20746),
                    day._replace(roster_root=word(1)), day._replace(grant_pin=word(2))):
            with self.assertRaises(ValueError):
                t.Enrollment(self.pins, (bad,))
        shifted = tuple(g._replace(first_slot=576) for g in self.rows)
        with self.assertRaisesRegex(ValueError, "reassigned"):
            t.Enrollment(self.pins, (day, self.day(shifted, 20748)))

    def test_raw_leaf_checked_before_signature_verification(self):
        e = t.Enrollment(self.pins, (self.day(),))
        request = e.prepare(block(self.pins, 289), "randao", 1, self.kid)
        for signature in (bytes(96), bytes(2263), bytes(2265), bytes(2264), b"\1" + bytes(2263)):
            with self.assertRaisesRegex(ValueError, "physical leaf"):
                t.verify_shs(request, signature, self.fail)
        with self.assertRaisesRegex(ValueError, "rejected"):
            t.verify_shs(request, (1).to_bytes(4, "big") + bytes(2260), lambda *_: False)


if __name__ == "__main__":
    import argparse
    import unittest

    from .sync_signer import reference

    parser = argparse.ArgumentParser(description="Check the signed duties with the pinned leanXMSS reference.")
    parser.add_argument("xmss", help="path to the pinned evm/xmss.py")
    PrefixTest.verifier = reference(parser.parse_args().xmss)
    unittest.main(argv=[__name__, "-v", "PrefixTest.test_signed_duty_export"])
