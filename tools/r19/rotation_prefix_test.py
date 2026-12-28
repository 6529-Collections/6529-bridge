"""Read-only public fixture checks. Native signatures and votes run in local BlsWindow."""

from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import hx
from reader.codec import blob, num, u
from . import rotation_frames
from . import rotation_prefix as prefix
from . import shs_cost
from .native_relay_test import export_profile, export_roster, state_bytes
from .shs_frames_test import manifest, row
from .shs_frontier import idle_context
from .shs_register_test import HANDOVER_SHA, claims


def _states(initial, batch, head):
    """Each expected block root comes from its successor, except the pinned tip."""
    states = [dict(root=hx(initial[2]))]
    for height, (body, state, *_) in enumerate(batch, 1):
        parent = batch[height][0][60:92] if height < len(batch) else head
        end = 422 + 25 * num(body[322:326])
        context = idle_context(body[end:])
        _, fields = prefix.shs_frames.prior(batch, height, hx(parent))
        states.append(dict(root=hx(parent), slot=height, height=height, fieldsHash=hx(fields),
                           randaoMix=hx(context[96:]), state=hx(state_bytes(state))))
    return states


def _manifest(initial, day, heads, value, parent, pin):
    config = (initial[-1][0], initial[1], initial[4][-1], 288, 1, 1)
    trial = manifest(encode(prefix.shs_fixture.OPENINGS, [config, day, heads]))
    trial.update(parent=hx(parent), trial_id=3, manifest_pin=hx(pin))
    trial["config"]["pin"] = hx(value[:32])
    trial["grant"]["pin"] = hx(value[64:96])
    trial["openings"].update(first_epoch=(day[0] - 20746) * 36, epochs=36, pin=hx(value[96:128]))
    return trial


class OldPrefixTest(TestCase):
    """Cross-check the common history format against the separate 64-slot trial."""

    @classmethod
    def setUpClass(cls):
        old = shs_cost.REGISTERED
        cls.initial, cls.first, cls.second, cls.batch = decode(
            prefix.LAYOUT, shs_cost.fixed(old.prefix, old.prefix_sha)
        )
        prior, peaks, _, _ = decode(
            prefix.shs_frames.BUNDLE, shs_cost.fixed(old.prefix.with_name("suffix-02.abi"), old.bundle_sha)
        )
        cls.prior = (prior, peaks)
        cls.states = _states(cls.initial, cls.batch, old.head)
        cls.profile = dict(export_profile(cls.initial), firstRoster=export_roster(20746, cls.first))

    def test_native_anchor_reconstruction_and_independent_selection(self):
        self.assertEqual(prefix._anchor(self.profile), self.initial)
        self.assertNotEqual(prefix.wire.pin(self.initial), prefix.ANCHOR)
        changed = deepcopy(self.profile["firstRoster"])
        changed["entries"][0]["weight"] += 1
        for change in (dict(activationId=hx(bytes(32))), dict(anchorRoot=hx(bytes(32))),
                       dict(anchorHeader=hx(self.initial[5][:-1] + b"\x01")),
                       dict(firstRoster=changed)):
            with self.subTest(field=list(change)), self.assertRaises(ValueError):
                prefix._anchor(dict(self.profile, **change))

    def test_priors_and_every_history_peak_match_the_registered_trial(self):
        previous = prefix._priors(self.batch, self.states)
        self.assertEqual(self.prior, previous)
        self.assertEqual(tuple(x[0][2] for x in previous[0]), (264, 272, 280, 287))
        self.assertEqual(decode(prefix.PRIOR, encode(prefix.PRIOR, previous)), previous)

    def test_rejects_other_branch_or_missing_parent(self):
        for field in ("fieldsHash", "root", "randaoMix"):
            states = list(self.states)
            states[1] = dict(states[1], **{field: states[2][field]})
            with self.subTest(field=field), self.assertRaises(ValueError):
                prefix._priors(self.batch, states)
        with self.assertRaisesRegex(ValueError, "incomplete old prefix"):
            prefix._priors(self.batch[:-1], self.states[:-1])

    def test_finality_encoding_matches_full_native_value_at_realization(self):
        handover = shs_cost.fixed(shs_cost.REGISTERED.prefix.with_name("handover-02.abi"), HANDOVER_SHA)
        _, proof = decode(["bytes", "bytes"], handover)
        block, _, _ = prefix.record(self.batch, self.states, 280)
        value = block.value(bytes.fromhex("0c1a"), proof)
        finalized = (33, blob(self.states[264]["root"]))
        current = (34, blob(self.states[272]["root"]))
        self.assertEqual(prefix._ffg_bytes((15, finalized, current, finalized, 106500, 0, 34)), value)
        earlier, _, _ = prefix.record(self.batch, self.states, 264)
        with self.assertRaisesRegex(ValueError, "proof header"):
            earlier.value(bytes.fromhex("0c1a"), proof)

    def test_rebuild_roster_and_check_denominators(self):
        roster = export_roster(20747, self.second)
        rows, value = prefix._roster(roster, 20747)
        self.assertEqual(tuple(rows), self.second)
        self.assertEqual(value[:32], self.batch[263][1][12])
        self.assertEqual(value[64:], u(6, 4) + u(6, 4) + u(106500) + u(106500) + u(0))
        roster["root"] = hx(value[:32])
        for field in ("keys", "accounts", "w", "x", "f"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "different roster"):
                prefix._roster(dict(roster, **{field: 1}), 20747)
        roster["entries"][0]["weight"] += 1
        with self.assertRaisesRegex(ValueError, "different roster"):
            prefix._roster(roster, 20747)

    def test_prior_trial_manifest_and_archive_cannot_select_the_rotation(self):
        old = shs_cost.REGISTERED
        grant = manifest(shs_cost.fixed(old.prefix.with_name("trial-02.abi"), old.day_sha))
        grant["trial_id"] = 2
        with self.assertRaisesRegex(ValueError, "wrong trial"):
            prefix.setup(grant, export_roster(20747, self.second), b"", b"")
        raw = b"".join(u(len(frame[0])) + frame[0] for frame in self.batch)
        with self.assertRaisesRegex(ValueError, "wrong trial input"):
            prefix.fixed(SimpleNamespace(name="blocks.bin", read_bytes=lambda: raw))
        with self.assertRaisesRegex(ValueError, "different profile"):
            prefix.preflight(b"{}")

    def test_native_enrollment_mode_is_mandatory(self):
        lab = Mock(receipts=[dict(tx="local")])
        lab.rpc.return_value = dict(logs=[])
        lab.call.side_effect = [prefix.ANCHOR, bytes([1]) * 32]
        with self.assertRaisesRegex(ValueError, "wrong deployment mode"):
            prefix.replay(lab, self.initial, [], self.batch, self.states, {}, b"")
        lab.push.assert_called_once_with("BlsWindow", "constructor", prefix.ANCHOR, self.initial, bytes(32), seat=0)


class RotationTest(TestCase):
    """Re-open Trial 03 without relying on the original JSON or a live node."""

    @classmethod
    def setUpClass(cls):
        def frozen(name):
            path = shs_cost.REGISTERED.prefix.with_name(name + "-03.abi")
            return shs_cost.fixed(path, prefix.OUTPUTS[name])

        cls.prefix = frozen("prefix")
        cls.start, first, cls.incoming, cls.batch = decode(prefix.LAYOUT, cls.prefix)
        cls.profile = dict(export_profile(cls.start), firstRoster=export_roster(20746, first))
        cls.states = _states(cls.start, cls.batch, prefix.HEAD)
        cls.prior = frozen("prior")
        cls.enrollment = frozen("day1")
        (day, heads, _, cls.roster_proof, cls.registration), = decode([prefix.SETUP], cls.enrollment)
        cls.roster = export_roster(20747, cls.incoming)
        cls.fix, _, _ = prefix.record(cls.batch, cls.states, 264)
        cls.value = cls.fix.value(bytes.fromhex("0c28") + u(20747, 4), cls.registration)
        cls.trial = _manifest(cls.start, day, heads, cls.value, prefix.HEAD, prefix.MANIFEST)

    def test_genesis_and_exact_archive(self):
        self.assertEqual(prefix._anchor(self.profile), self.start)
        self.assertEqual(prefix.wire.pin(self.start), prefix.ANCHOR)
        archive = b"".join(u(len(row[0])) + row[0] for row in self.batch)
        self.assertEqual(sha256(archive).hexdigest(), prefix.HASHES["blocks.bin"])
        self.assertEqual(prefix.fixed(SimpleNamespace(name="blocks.bin", read_bytes=lambda: archive)), archive)
        self.assertEqual(encode(prefix.PRIOR, prefix._priors(self.batch, self.states)), self.prior)

    def test_setup_reads_native_proofs_from_the_same_fix(self):
        self.assertEqual((self.fix.slot, self.fix.height, self.fix.epoch), (264, 264, 33))
        self.assertEqual(self.fix.root, prefix.FIX)
        self.assertEqual(len(self.value), 148)
        self.assertEqual(self.value[128:], u(6, 4) + u(288) + u(576))
        day = prefix.setup(self.trial, self.roster, self.roster_proof, hx(self.registration))
        self.assertEqual(day[2], self.incoming)
        self.assertEqual(encode([prefix.SETUP], [day]), self.enrollment)
        roster = self.fix.value(bytes.fromhex("0c17") + u(20747, 4), day[3])
        self.assertEqual(roster[:32], self.value[32:64])
        self.assertEqual((len(roster), roster[64:68]), (97, u(6, 4)))

    def test_setup_rejects_wrong_slot_ranges_or_identity(self):
        for field, value in (("first_slot", 576), ("slot_count", 64), ("key_id", hx(bytes(32)))):
            trial = deepcopy(self.trial)
            trial["grant"]["rows"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                prefix.setup(trial, self.roster, self.roster_proof, self.registration)
        for name, value in (("first_epoch", 72), ("epochs", 8)):
            trial = deepcopy(self.trial)
            trial["openings"][name] = value
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "wrong opening window"):
                prefix.setup(trial, self.roster, self.roster_proof, self.registration)
        with self.assertRaisesRegex(ValueError, "different manifest"):
            prefix.setup(dict(self.trial, parent=hx(self.fix.root)), self.roster, self.roster_proof, self.registration)

    def test_same_setup_format_opens_day_two_at_552_with_parent_575(self):
        old = shs_cost.REGISTERED.prefix
        data = shs_cost.fixed(old.with_name("day2-03.abi"),
                              "e80ad2d53122644eccfbedcd1c612dcc80a63135ebc75564fc9dfbee7dc43565")
        suffix = shs_cost.fixed(old.with_name("suffix-03.abi"),
                                "bfae691c68715f353a8c42e6d9212cbf6ad758541dd1c10fedb04da42de75faf")
        (day, heads, entries, proof, registration), = decode([prefix.SETUP], data)
        batch, _, _ = decode(rotation_frames.SUFFIX, suffix)
        fix = batch[552 - 288]
        self.assertEqual((fix[0][2], fix[-1][:458]), (552, proof[:458]))
        parent = blob(row(batch[575 - 288])["root"])
        value = claims(fix[0], registration, bytes.fromhex("0c28") + u(20748, 4))
        self.assertEqual(value[128:], u(5, 4) + u(576) + u(864))
        pin = blob("0x7974eabaffd49a2a0d24793add02bcf40d5dbae63174d1831cb51c75c5531e59")
        trial = _manifest(self.start, day, heads, value, parent, pin)
        roster = export_roster(20748, entries)
        second = prefix.setup(trial, roster, proof, registration)
        self.assertEqual(encode([prefix.SETUP], [second]), data)
        self.assertEqual(sum(e[-1] for e in second[2]), 90000)
        with self.assertRaisesRegex(ValueError, "different fixing blocks"):
            prefix.setup(trial, roster, self.roster_proof, registration)

    def test_setup_rejects_mismatched_headers_or_other_proofs(self):
        other = self.registration[:6] + blob(self.states[272]["fieldsHash"]) + self.registration[38:]
        with self.assertRaisesRegex(ValueError, "different fixing blocks"):
            prefix.setup(self.trial, self.roster, self.roster_proof, other)
        for proof in (self.roster_proof, self.registration[:-1], self.registration + b"\x00"):
            with self.subTest(size=len(proof)), self.assertRaises(ValueError):
                prefix.setup(self.trial, self.roster, self.roster_proof, proof)

    def test_registration_must_match_the_list_and_opening_heads(self):
        changed = deepcopy(self.roster)
        changed["entries"][0]["weight"] += 1
        with self.assertRaisesRegex(ValueError, "wrong grant roster"):
            prefix.setup(self.trial, changed, self.roster_proof, self.registration)
        grant = deepcopy(self.trial)
        grant["grant"]["rows"][0]["opening_head"] = hx(keccak(b"other trial opening"))
        with self.assertRaisesRegex(ValueError, "different openings"):
            prefix.setup(grant, self.roster, self.roster_proof, self.registration)
