"""Trial 02 state proofs and profile selection, using only the checked ABI fixtures.

The old records and Merkle openings are real synthetic Validator outputs.
In-memory contract responses cover the install sequence only. The EVM
rehearsal separately replays the native signatures and consensus.
"""

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h, hx
from identity.verify import member
from reader.codec import blob, u
from . import native_relay as wire
from . import shs_cost as cost
from . import shs_fixture as fixture
from . import shs_frames as frames
from . import shs_frontier as history
from . import shs_register as register
from .shs_frames_test import manifest, row, state_bytes
from .shs_link_cost import REGISTERED_LINK_SHA
from .shs_links import CASES, LINK, RUNS

TRIAL = cost.REGISTERED
DAY = u(20747, 4)
KEY = bytes.fromhex("0c28") + DAY
HANDOVER_SHA = "42fe1ee939200fe039e09a808228eb1c1b014ea0998c9af74b62bcb8b5c69c9f"
PLAN = bytes.fromhex("b9891ee461c245c3ba9fbdef314d033cfae84022c4b6dc14bc67c6f7bdcd87c9")
PINS = {
    "ShsLink": bytes.fromhex("ac8674885a54ed3e873f67274f66f8200a6304d4bda438beb4a47d8c80c1fef4"),
    "ShsRelay": bytes.fromhex("0c32ed886adb8980c35893516f150b621f1ab6c45c2723480f9013151d2cd527"),
}


def frozen(name, digest):
    return cost.fixed(TRIAL.prefix.with_name(name + "-02.abi"), digest)


def prior_rows(prior):
    states = {}
    for state, fields in prior:
        height = state[2]
        packed = state_bytes(state)
        root = h("BlockRoot.v1", 1, keccak(packed), fields)
        states[height] = dict(slot=height, height=height, root=hx(root), fieldsHash=hx(fields), state=hx(packed))
    return states


def claims(state, proof, key):
    packed = state_bytes(state)
    words = tuple(packed[i:i+32] for i in range(0, len(packed), 32))
    return member(hx(proof), proof[6:38], words, key)


class RegisteredTest(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prefix = frozen("prefix", TRIAL.prefix_sha)
        cls.initial, _, cls.incoming, cls.blocks = decode(register.LAYOUT, cls.prefix)
        cls.day = frozen("trial", TRIAL.day_sha)
        cls.proof = frozen("registration", TRIAL.registration_sha)
        cls.prior, cls.peaks, cls.batch, cls.claim = decode(frames.BUNDLE, frozen("suffix", TRIAL.bundle_sha))
        cls.states = prior_rows(cls.prior)
        fixing, _, _ = register.record(cls.blocks, cls.states, 264)
        value = fixing.value(KEY, cls.proof)
        # Recover the three independent trial commitments from the registration.
        cls.trial = manifest(cls.day)
        cls.trial.update(trial_id=2, parent=cls.states[287]["root"], manifest_pin=hx(TRIAL.manifest))
        cls.trial["config"]["pin"] = hx(value[:32])
        cls.trial["grant"]["pin"] = hx(value[64:96])
        cls.trial["openings"]["pin"] = hx(value[96:128])
        roster, final = decode(["bytes", "bytes"], frozen("handover", HANDOVER_SHA))
        cls.hand = dict(
            authorization=dict(root=hx(fixing.root), key=hx(KEY), stateProof=hx(cls.proof),
                               value=hx(bytes.fromhex("0c280001") + value), nextRosterProof=hx(roster)),
            realized=dict(root=cls.states[280]["root"], stateProof=hx(final)),
        )

    def test_registered_history_starts_at_its_own_anchor(self):
        self.assertEqual(wire.pin(self.initial), TRIAL.anchor)
        self.assertNotEqual(TRIAL.anchor, cost.ORIGINAL.anchor)
        archive = b"".join(u(len(block[0])) + block[0] for block in self.blocks)
        source = SimpleNamespace(name="blocks.bin", read_bytes=lambda: archive)
        self.assertEqual(register.fixed(source), archive)
        rec, header, context = register.record(self.blocks, self.states, 287)
        self.assertEqual(rec.root, TRIAL.head)
        parent = dict(self.states[287], header=hx(header), context=hx(context), network=hx(rec.network),
                      timeMs=rec.native_ms, rule=rec.rule, stateCommitment=hx(header[216:248]))
        accepted = dict(prefixAbiSha256=TRIAL.prefix_sha, historySha256=sha256(archive).hexdigest(),
                        bootstrap=hx(TRIAL.anchor), genesis=hx(self.initial[2]), network=hx(rec.network),
                        activation=hx(self.initial[1]), scheduleRoot=hx(self.initial[4][-1]), firstDay=20746,
                        slotsPerDay=288, slotsPerEpoch=8, cutoverSlot=288, parent=parent)
        start = history.frontier(accepted, self.prefix, registered=True)
        self.assertEqual(start, (287, self.blocks[-1][1][15], list(self.peaks)))
        with self.assertRaisesRegex(ValueError, "different BLS prefix"):
            history.frontier(accepted, self.prefix)
        with self.assertRaisesRegex(ValueError, "wrong anchor"):
            history.frontier(dict(accepted, bootstrap=hx(cost.ORIGINAL.anchor)), self.prefix, registered=True)

    def test_old_day_registration_and_later_realization(self):
        self.assertEqual(register.registration(self.blocks, self.states, self.hand, self.trial), self.proof)
        self.assertEqual(fixture.keys(self.trial, registered=True), self.day)
        _, (day, root, grants), heads = decode(fixture.OPENINGS, self.day)
        self.assertEqual((day, len(heads)), (20747, 6))
        self.assertEqual(self.blocks[263][1][12:14], (root, 288))
        self.assertEqual([g[0] for g in grants], [entry[3] for entry in self.incoming])
        self.assertEqual({g[1:3] for g in grants}, {(288, 64)})
        self.assertEqual(self.states[264]["root"], "0x655e27ed2fd4c153c699db0d2d9c859a2e1d9ebdb006557b6d13fd61e40507b7")
        value = blob(self.hand["authorization"]["value"], 152)
        self.assertEqual((value[36:68], value[132:]), (root, u(6, 4) + u(288) + u(352)))

    def test_registration_requires_the_fix_key_and_all_three_openings(self):
        auth = self.hand["authorization"]
        for section, change in (
            ("authorization", dict(root=self.states[272]["root"])),
            ("authorization", dict(key=hx(bytes.fromhex("0c28") + u(20746, 4)))),
            ("authorization", dict(value=hx(blob(auth["value"], 152)[:-8] + u(351)))),
            ("authorization", dict(stateProof=auth["nextRosterProof"])),
            ("authorization", dict(nextRosterProof=auth["stateProof"])),
            ("realized", dict(root=self.states[287]["root"])),
            ("realized", dict(stateProof=auth["stateProof"])),
        ):
            hand = deepcopy(self.hand)
            hand[section].update(change)
            with self.subTest(section=section, keys=tuple(change)), self.assertRaises(ValueError):
                register.registration(self.blocks, self.states, hand, self.trial)
        other = deepcopy(self.trial)
        other["grant"]["pin"] = hx(cost.GRANT)
        with self.assertRaisesRegex(ValueError, "wrong registration"):
            register.registration(self.blocks, self.states, self.hand, other)

    def test_trial_inputs_are_separate(self):
        legacy = cost.ORIGINAL
        old = cost.fixed(legacy.prefix.with_name("trial-01.abi"), legacy.day_sha)
        with self.assertRaisesRegex(ValueError, "different trial"):
            fixture.keys(manifest(old), registered=True)
        with self.assertRaisesRegex(ValueError, "different trial"):
            fixture.keys(self.trial)
        for name, digest in (("prefix", legacy.prefix_sha), ("trial", legacy.day_sha), ("suffix", legacy.bundle_sha)):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "different frozen input"):
                frozen(name, digest)
        self.assertEqual(register.HASHES["suffix.json"], TRIAL.source_sha)
        self.assertNotEqual(TRIAL.source_sha, legacy.source_sha)

    def test_suffix_opens_two_finalized_roots_and_one_nic(self):
        roots = {}
        for frame in self.batch:
            item = row(frame)
            self.assertEqual(frames.frame(item), frame)
            state, proof = frame[0], frame[-1]
            slot = state[2]
            roots[slot] = blob(item["root"])
            finality = claims(state, proof, bytes.fromhex("0c1a"))
            if slot in (312, 328):
                self.assertEqual(finality[81:121], u((slot - 16) // 8) + roots[slot - 16])
            if slot == 296:
                self.assertEqual(self.claim[6:38], proof[6:38])
                self.assertEqual(claims(state, self.claim, frames.NIC), u(36, 16) + u(1))
        self.assertEqual(list(roots), list(range(288, 329)))
        self.assertEqual(sum(bool(b[6]) for b in self.batch), 29)
        before, epochs, packets = decode(RUNS, frozen("links", REGISTERED_LINK_SHA))
        self.assertEqual(list(zip(before, epochs, strict=True)), CASES)
        for epoch, packet in zip(epochs, packets, strict=True):
            link, = decode([LINK], packet)
            start = epoch * 8 - 288
            self.assertEqual(link[0], (self.batch[start][0], self.batch[start][-1][6:38]))
            self.assertEqual(link[2], roots[epoch * 8 + 8])
            self.assertEqual(link[-1], self.batch[start+16:start+25])

    def test_projected_export_keeps_the_registered_absence(self):
        rows = []
        for state, _, _, _, _, voter, vote, proof in self.batch:
            f = claims(state, proof, bytes.fromhex("0c1a"))
            slot = state[2]
            votes = [dict(index=voter, slot=slot-1)] if vote else []
            rows.append(dict(slot=slot, votes=votes, after=dict(previous_weight=int.from_bytes(f[121:129], "big"),
                                                               current_weight=int.from_bytes(f[129:137], "big"))))
        rows[0]["parent"] = self.states[287]["root"]
        rows[24]["before"] = rows[23]["after"]
        self.assertEqual(rows[24]["before"]["current_weight"], 89000)
        doc = dict(synthetic=True, blocks=rows, manifest_pin=hx(TRIAL.manifest), W=106500, X=106500, F=0,
                   absent=dict(epoch=38, index=5, slot=311, still_justified=True))
        # This in-memory projection has its own digest. Keep the native JSON pin unchanged.
        def read():
            data = json.dumps(doc, sort_keys=True).encode()
            source = SimpleNamespace(name="projection", read_bytes=lambda: data)
            return cost.source(source, replace(TRIAL, source_sha=sha256(data).hexdigest()))

        self.assertEqual(read(), doc)
        doc["absent"]["index"] = cost.ORIGINAL.absent
        with self.assertRaisesRegex(ValueError, "wrong trial participation"):
            read()
        doc["absent"]["index"] = 5
        rows[24]["votes"].append(dict(index=5, slot=311))
        with self.assertRaisesRegex(ValueError, "wrong included voters"):
            read()

    def install_lab(self, link, *, height=264, grant=cost.ZERO, installed=TRIAL.manifest, destination_root=None):
        rec, _, _ = register.record(self.blocks, self.states, 264)
        latest = encode(register.LATEST, (rec.root, 33, height, height, rec.rule, rec.native_ms))
        state, _ = self.prior[0]
        checkpoint = encode([cost.STATE], [(
            rec.network, destination_root or rec.root, keccak(state_bytes(state)), rec.epoch, rec.slot, rec.height,
            rec.native_ms, rec.rule, state[16], state[11], state[15], 3 if link == "ShsLink" else 2,
        )])
        lab = Mock(addresses={"BlsWindow": "prefix", "TrialDuties": "duties", link: "settlement"}, receipts=[{}])
        lab.call.side_effect = [TRIAL.head, self.blocks[263][1][12], latest, grant, PLAN, installed,
                                PINS[link], checkpoint]
        return lab

    def test_both_installations_derive_enrollment_from_old_state(self):
        _, day, heads = decode(fixture.OPENINGS, self.day)
        for link in PINS:
            with self.subTest(link=link):
                lab = self.install_lab(link)
                pin, batch, claim, weights = cost.install(lab, direct=link == "ShsLink", trial=TRIAL)
                self.assertEqual((pin, batch, claim), (PINS[link], self.batch, self.claim))
                self.assertEqual((sum(weights), sum(weights) - weights[5]), (106500, 89000))
                constructors = [c.args for c in lab.push.call_args_list if c.args[1] == "constructor"]
                window, duties, verifier, app = constructors
                self.assertEqual(window, ("BlsWindow", "constructor", TRIAL.anchor, self.initial, bytes(32)))
                self.assertEqual(duties[:6], ("TrialDuties", "constructor", "prefix", bytes(32), day, heads))
                self.assertEqual(duties[7:], (self.proof,))
                expected = (self.prior[0],) if link == "ShsLink" else (self.prior, self.peaks)
                self.assertEqual(verifier, (link, "constructor", "duties", pin, *expected))
                self.assertEqual(app, ("StateFacts", "constructor", "settlement", pin))
                self.assertEqual(lab.receipts[-1], dict(registrationSha256=sha256(self.proof).hexdigest(),
                                                        registrationBlockRoot=self.states[264]["root"],
                                                        registrationHeight=264, manifest=hx(TRIAL.manifest)))

    def test_no_fallback_to_an_earlier_checkpoint_or_trial_01(self):
        for change, error in (
            (dict(height=256), "old-day finality"),
            (dict(grant=cost.GRANT), "native registration"),
            (dict(installed=cost.ORIGINAL.manifest), "different registered manifest"),
        ):
            with self.subTest(change=change):
                lab = self.install_lab("ShsRelay", **change)
                with self.assertRaisesRegex(ValueError, error):
                    cost.install(lab, trial=TRIAL)
                self.assertFalse(any(c.args[0] == "ShsRelay" for c in lab.push.call_args_list))

    def test_starting_height_alone_does_not_identify_the_checkpoint(self):
        lab = self.install_lab("ShsLink", destination_root=blob(self.states[272]["root"]))
        with self.assertRaisesRegex(ValueError, "different starting checkpoint"):
            cost.install(lab, direct=True, trial=TRIAL)

    def test_prefix_replay_requires_native_mode_at_deployment(self):
        lab = Mock(receipts=[dict(tx="tx")])
        lab.rpc.return_value = dict(logs=[])
        lab.call.return_value = cost.GRANT
        with self.assertRaisesRegex(ValueError, "wrong deployment mode"):
            register.replay(lab, self.initial, [], self.blocks, self.states, self.hand, self.day, self.proof)
        lab.push.assert_called_once_with("BlsWindow", "constructor", TRIAL.anchor, self.initial, bytes(32), seat=0)
