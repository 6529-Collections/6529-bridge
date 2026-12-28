"""Native single-root proof examples. No host, Validator process or RPC needed."""

from hashlib import sha256
from unittest import TestCase

from eth_abi import decode, encode

from reader.codec import blob, parse

from . import state_fixture as fixture
from .validator_window import parse_record


def hx(value):
    return "0x" + value.hex()


class StateFixture(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = (fixture.BASE / "proofnic.abi").read_bytes()
        cls.prior = (fixture.BASE / "prior-nic.bin").read_bytes()
        cls.args = decode(fixture.TYPES, cls.data)
        cls.pin = parse((fixture.BASE / "proofnic.pin.json").read_bytes())
        cls.record = parse_record(cls.args[0], fixture.NETWORK)
        cls.proofs = cls.args[4]
        cls.keys = tuple(blob(k, None) for k in cls.pin["stateKeys"])
        cls.live = (fixture.BASE / "prooflive.abi").read_bytes()
        cls.live_args = decode(fixture.TYPES, cls.live)
        cls.personal = (fixture.BASE / "prooflive-art-rating.bin").read_bytes()

    def test_exact_state(self):
        self.assertEqual(sha256(self.data).hexdigest(),
                         "04d0f7c2da2112ba8e4c5fbf70e29fd28b5d76a061979739a20c89f01a7b15a3")
        self.assertEqual(fixture.verify(self.data), {
            "height": 1895, "epoch": 237, "day": 20752, "walletTDH": 24540, "identityTDH": 24540,
            "weightBasis": 20752, "weight": 24540, "nic": 36, "raters": 1, "nicUpdatedHeight": 1893,
            "previous": 235, "rep": None, "artRep": None, "provedAbsent": 3,
        })

    def test_positive_rep_and_individual_same_block(self):
        self.assertEqual(sha256(self.live).hexdigest(),
                         "8461a1aff6c3f8af336d9c78a79a17c6430ada118644b0f766940ee20d9185bb")
        self.assertEqual(sha256(self.personal).hexdigest(),
                         "dd59e900c5e2cd552b1b9bca073fa0ff9f6434fed65980b807d9acb8604e1d4b")
        self.assertEqual(fixture.verify(self.live, name="prooflive"), {
            "height": 1855, "epoch": 232, "day": 20752, "walletTDH": 24540, "identityTDH": 24540,
            "weightBasis": 20752, "weight": 24540, "nic": 36, "raters": 1, "nicUpdatedHeight": 1845,
            "previous": 230, "rep": 17, "artRep": 17, "categoryCreatedHeight": 1804, "provedAbsent": 0,
        })
        key = fixture.individual_key(fixture.synthetic_person(0), self.live_args[2], fixture.ART)
        row = {"key": hx(key), "member": True, "stateProof": hx(self.personal)}
        bundle = {"record": hx(self.live_args[0]), "proofs": [row]}
        self.assertEqual(fixture.art_rating(self.personal, self.live, bundle=bundle), {
            "height": 1855, "epoch": 232, "rating": 17, "artUpdatedHeight": 1804, "categoryCreatedHeight": 1804,
        })
        for other in (dict(bundle, record=hx(self.args[0])), dict(bundle, proofs=[dict(row, member=False)]),
                      dict(bundle, proofs=[dict(row, key=hx(self.keys[10]))]), dict(bundle, proofs=[])):
            with self.assertRaises(ValueError):
                fixture.art_rating(self.personal, self.live, bundle=other)

    def test_cannot_substitute_rep_sources(self):
        args = self.live_args
        proofs = args[4]
        block = parse_record(args[0], fixture.EXAMPLES["prooflive"][0])
        rater, recipient = fixture.synthetic_person(0), args[2]
        for bad in (fixture.individual_key(recipient, recipient, fixture.ART),
                    fixture.individual_key(rater, rater, fixture.ART),
                    fixture.individual_key(rater, recipient),
                    fixture.individual_key(rater, recipient, bytes(32))):
            with self.assertRaises(ValueError):
                block.value(bad, self.personal)
        for wrong in (*proofs[7:11], self.personal[:-1], self.personal + b"\0"):
            with self.assertRaises(ValueError):
                fixture.art_rating(wrong, self.live)
        # Equal totals still have distinct keys. Absence on a different network also fails.
        for i, wrong in ((7, proofs[8]), (8, proofs[7]), (8, self.personal), (8, self.proofs[8]),
                         (9, self.proofs[9]), (10, self.personal), (10, self.proofs[10])):
            swapped = list(proofs)
            swapped[i] = wrong
            with self.subTest(index=i), self.assertRaises(ValueError):
                fixture.verify(encode(fixture.TYPES, (*args[:4], swapped, args[5])), name="prooflive")

    def test_prior_nic_needs_the_carried_finalized_root(self):
        self.assertEqual(fixture.prior_nic(self.prior, self.data),
                         {"height": 1879, "epoch": 235, "nic": 27, "raters": 1})
        for wrong in (self.proofs[6], self.proofs[10], self.prior[:-1], self.prior + b"\0"):
            with self.assertRaises(ValueError):
                fixture.prior_nic(wrong, self.data)

    def test_two_links_to_oldest_nic(self):
        link = (fixture.BASE / "prior-finality.bin").read_bytes()
        oldest = (fixture.BASE / "prior-older-nic.bin").read_bytes()
        self.assertEqual(fixture.prior_nic(oldest, self.data, link=link),
                         {"height": 1863, "epoch": 233, "nic": 31, "raters": 1})
        for wrong, hop in ((self.prior, link), (oldest, None), (oldest, link[:-1]), (oldest, self.proofs[11]),
                           (self.proofs[6], link), (oldest[:-1], link)):
            with self.assertRaises(ValueError):
                fixture.prior_nic(wrong, self.data, link=hop)

    def test_each_opening_binds_its_exact_key_and_root(self):
        for i in range(12):
            for change in (self.proofs[(i + 1) % 12], self.proofs[i][:458], self.proofs[i][:-1], self.proofs[i] + b"\0",
                           self.proofs[i][:6] + bytes(32) + self.proofs[i][38:]):
                items = list(self.proofs)
                items[i] = change
                with self.subTest(index=i), self.assertRaises(ValueError):
                    fixture.verify(encode(fixture.TYPES, (*self.args[:4], items, self.args[5])))

    def test_prior_cannot_substitute_for_current_proof(self):
        items = list(self.proofs)
        items[6] = self.prior
        with self.assertRaises(ValueError):
            fixture.verify(encode(fixture.TYPES, (*self.args[:4], items, self.args[5])))

    def test_empty_and_other_leaf_absence_are_proofs(self):
        terminals = set()
        for i in (7, 8, 9):
            key, proof = self.keys[i], self.proofs[i]
            tail = 504 + len(key)
            terminal = proof[tail + 2]
            terminals.add(terminal)
            fixture.verify_absent(self.record, key, proof)
            for position in (458, 503 + len(key), tail + 2, tail + 3, tail + 4, len(proof) - 1):
                invalid = bytearray(proof)
                invalid[position] ^= 0x80
                with self.subTest(index=i, position=position), self.assertRaises(ValueError):
                    fixture.verify_absent(self.record, key, bytes(invalid))
        self.assertEqual(terminals, {2, 3})

    def test_wrong_subject_category_and_wallet_path(self):
        for i, other in ((1, bytes(20)), (2, fixture.synthetic_person(0)), (3, bytes(32)),
                         (3, b"\xff" * 32), (5, (self.args[5][0], self.args[5][1], ()))):
            args = list(self.args)
            args[i] = other
            with self.subTest(index=i), self.assertRaises(ValueError):
                fixture.verify(encode(fixture.TYPES, args))

    def test_round_trip_from_native_fields(self):
        self.round_trip("proofnic", self.data, (7, 8, 9))
        self.round_trip("prooflive", self.live, ())

    def round_trip(self, name, data, absent):
        record, addr, _, _, proofs, (standing, index, siblings) = decode(fixture.TYPES, data)
        pin = parse((fixture.BASE / f"{name}.pin.json").read_bytes())
        rows = [{"key": k, "member": i not in absent, "stateProof": hx(p)}
                for i, (k, p) in enumerate(zip(pin["stateKeys"], proofs, strict=True))]
        block = parse_record(record, fixture.EXAMPLES[name][0])
        day = block.value(blob(rows[1]["key"], None), proofs[1])

        def number(start, size=8):
            return int.from_bytes(day[start:start + size], "big")

        opening = {
            "day": 20752, "boundary": number(0), "tdhRuleId": hx(day[8:40]), "cutoff": number(40),
            "block": hx(day[48:80]), "cutoffTime": number(80), "walletRoot": hx(day[88:120]),
            "walletCount": number(120, 4), "identityCount": number(124, 4), "tdh": number(128),
            "tokenRoot": hx(day[136:168]), "tokenCount": number(168, 4),
            "network": hx(fixture.DAILY_NETWORK), "root": hx(block.words[9]),
            "wallet": addr, "index": index, "siblings": list(map(hx, siblings)),
            "standing": {
                "cid": hx(standing[0]), "identityTDH": standing[1],
                "walletTDH": standing[2], "walletCount": standing[3],
            },
        }
        bundle = {"record": hx(record), "proofs": rows}
        self.assertEqual(fixture.pack(bundle, opening, name=name), data)
        changed = dict(rows[7], member=not rows[7]["member"])
        for bad in (rows[1:], rows + rows[:1], rows[:7] + [changed] + rows[8:]):
            with self.assertRaises(ValueError):
                fixture.pack(dict(bundle, proofs=bad), opening, name=name)
        with self.assertRaises(ValueError):
            fixture.pack(bundle, dict(opening, network=hx(block.network)), name=name)

    def test_positive_art_decoder_in_isolation(self):
        # Field values only. This test has no signed block or finality implication.
        total = (17).to_bytes(16, "big") + (1).to_bytes(8, "big")
        entry = (3).to_bytes(4, "big") + b"Art" + (42).to_bytes(8, "big")
        self.assertEqual(fixture.art_totals(total, total, entry, 43),
                         {"rep": 17, "artRep": 17, "categoryCreatedHeight": 42, "provedAbsent": 0})
        for wrong in ((total, total, entry, 41), (total, total[:-1], entry, 43),
                      (total, total, entry.replace(b"Art", b"Cat"), 43)):
            with self.assertRaises(ValueError):
                fixture.art_totals(*wrong)

    def test_individual_rep_and_nic_have_separate_versions(self):
        rater, recipient = fixture.synthetic_person(0), self.args[2]
        self.assertEqual(fixture.individual_key(rater, recipient), self.keys[10])
        key = fixture.individual_key(rater, recipient, fixture.ART)
        self.assertEqual(key, b"\x07\x01" + rater + b"\x01\x01" + recipient + fixture.ART)
        self.assertNotIn(key, self.keys)
        with self.assertRaises(ValueError):
            self.record.value(key, self.proofs[10])
        individual = self.record.value(self.keys[10], self.proofs[10])
        self.assertEqual(fixture.direct_rating_height(individual, 36, 1895), 1893)
        for wrong in ((individual, 17, 1895), (individual, 36, 1892), (individual[:-1], 36, 1895),
                      (individual[:16] + b"\x01" + individual[17:], 36, 1895)):
            with self.assertRaises(ValueError):
                fixture.direct_rating_height(*wrong)
