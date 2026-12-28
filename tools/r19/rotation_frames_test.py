"""Recover the rotation from committed public ABI files without the source JSON."""

from copy import deepcopy
from unittest import TestCase

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h, hx, root
from reader.codec import blob, num, u
from . import rotation_frames as rotation
from . import rotation_prefix as prefix
from .shs_cost import fixed
from .shs_frames_test import manifest, row
from .shs_frontier import PREFIX, append, idle_context, native


def frozen(name):
    expected = {
        **prefix.OUTPUTS,
        "suffix": "bfae691c68715f353a8c42e6d9212cbf6ad758541dd1c10fedb04da42de75faf",
        "day2": "e80ad2d53122644eccfbedcd1c612dcc80a63135ebc75564fc9dfbee7dc43565",
    }
    return fixed(PREFIX.with_name(name + "-03.abi"), expected[name])


def enrollment(start, setup, parent):
    day, heads, _, _, registration = setup
    first = day[2][0][1]
    config = (start[-1][0], start[1], start[4][-1], 288, 1, 1)
    trial = manifest(encode(prefix.shs_fixture.OPENINGS, [config, day, heads]))
    state = prefix.shs_frames.unpack(registration[38:458])
    value = rotation._member(dict(header_fields_hash=hx(registration[6:38])), state,
                             bytes.fromhex("0c28") + u(day[0], 4), registration)
    trial["openings"].update(first_epoch=first // 8, epochs=36)
    pin = h("TrialManifest.v1", value[:32], value[64:96], value[96:128], parent, 1)
    trial.update(parent=hx(parent), trial_id=3, manifest_pin=hx(pin))
    return trial


def project(frames, batch, manifests, claims):
    """Reconstruct the CE context, body and header before checking their commitments."""
    block = frames[-1][0]
    mix = idle_context(block[422 + 25 * num(block[322:326]):])[96:]
    parent = prefix.HEAD
    _, peaks = decode(prefix.PRIOR, frozen("prior"))
    rows, peaks = [], list(peaks)
    finality = {}
    for frame in batch:
        state, index, opening, _, _, voter, vote, proof = frame
        network, rule, slot, stamp, epoch = state[:5]
        trial = manifests[slot >= 576]
        key = blob(trial["grant"]["rows"][index]["key_id"])
        pin = blob(trial["manifest_pin"])
        previous, mix = mix, h("ChainRandaoMix.v1", mix, keccak(opening))
        day = stamp // 86400000
        clock = u(slot) + u(stamp) + u(epoch) + u(day, 4) + u(rule, 4)
        context = clock + parent + key + mix
        history = append(peaks, slot, context)
        item = row(frame)
        finality[slot] = rotation._member(item, state, bytes.fromhex("0c1a"), proof)
        ffg = finality[slot]
        item.update(height=slot, day=day, epoch=epoch, time_ms=stamp, rule=rule, context=hx(context),
                    proposer_id=hx(key), parent=hx(parent), mix=hx(mix), previous_mix=hx(previous),
                    active_manifest=hx(pin), roster=hx(state[11]), history=hx(history),
                    history_frontier=hx(native(slot, peaks)),
                    after=dict(finalized=dict(epoch=num(ffg[81:89]), root=hx(ffg[89:121]))))
        if slot in claims:
            item["proofs"]["nic"]["state_proof"] = hx(claims[slot])
        raw = bytes.fromhex("41020001") + u(2 if vote else 1, 4) + u(1, 2) + u(1, 4) + u(128, 4) + context
        section = None
        if vote:
            duty = slot - 1
            roster = batch[duty - 288][0][11]
            source = finality[duty][41:81]
            target = u(duty // 8) + blob(rows[duty // 8 * 8 - 288]["root"])
            data = u(duty) + parent + source + target + roster
            item["votes"][0].update(input=hx(data), roster_root=hx(roster))
            item["votes"][0]["duty"]["key_id"] = manifests[duty >= 576]["grant"]["rows"][voter]["key_id"]
            section = b"SHV1" + u(voter, 4) + data
            raw += u(3, 2) + u(1, 4) + u(160, 4) + section
        item["body"] = hx(raw)
        body = rotation._body(item, section)
        descriptor = rotation._descriptor(pin, parent, frame, body)
        lanes = u(2, 4) + b"\x01" + u(0) + u(0x9184E72A0000, 16) + b"\x02" + u(0) + u(0x174876E8000, 16)
        header = (bytes.fromhex("41010001") + network + u(rule, 4) + u(slot) * 2 + parent + key
                  + opening + descriptor + pin + blob(item["proofs"]["state_commitment"]) + body
                  + root("TxResults.v1", []) + u(len(raw), 4) + u(1, 2) + lanes + bytes(96))
        item.update(body_root=hx(body), header=hx(header))
        rows.append(item)
        parent = blob(item["root"])
    return rows, finality


class RotationFramesTest(TestCase):
    @classmethod
    def setUpClass(cls):
        start, _, cls.incoming, cls.frames = decode(prefix.LAYOUT, frozen("prefix"))
        cls.data = frozen("suffix")
        cls.batch, old, new = decode(rotation.SUFFIX, cls.data)
        cls.claims = {552: old, 584: new}
        first, = decode([prefix.SETUP], frozen("day1"))
        second, = decode([prefix.SETUP], frozen("day2"))
        cls.entries = second[2]
        parent = blob(row(cls.batch[575 - 288])["root"])
        cls.manifests = enrollment(start, first, prefix.HEAD), enrollment(start, second, parent)
        cls.rows, cls.finality = project(cls.frames, cls.batch, cls.manifests, cls.claims)

    def test_reconstruct_native_suffix(self):
        _, batch, data = rotation._continuation(self.frames, self.rows, self.manifests)
        self.assertEqual(data, self.data)
        self.assertEqual(tuple(batch), self.batch)
        self.assertEqual(sum(bool(f[6]) for f in batch), 240)

    def test_boundary_vote_uses_old_roster_and_weight(self):
        item = deepcopy(self.rows[576 - 288])
        index = item["votes"][0]["index"]
        self.assertEqual(index, 3)
        self.assertEqual(rotation._vote(self.manifests, item, index), blob(item["body"], None)[-160:])
        self.assertNotEqual(self.incoming[index][3], self.entries[index][3])
        self.assertEqual(self.incoming[index][-1], 16500)
        self.assertEqual(num(self.finality[575][129:137]), 90000)
        self.assertEqual(num(self.finality[576][121:129]), 90000 + self.incoming[index][-1])
        self.assertEqual(num(self.finality[576][129:137]), 0)
        item["votes"][0]["roster_root"] = item["roster"]
        with self.assertRaisesRegex(ValueError, "vote duty"):
            rotation._vote(self.manifests, item, index)
        with self.assertRaisesRegex(ValueError, "duty index"):
            rotation._grant(self.manifests, 576, 5)

    def test_exact_rotation(self):
        rotation._rotation(self.incoming, self.entries)
        self.assertEqual(sum(entry[-1] for entry in self.entries), 90000)
        unchanged = (self.incoming[0], *self.entries[1:])
        wrong_survivor = (self.entries[0], self.incoming[2], *self.entries[2:])
        for wrong in (unchanged, wrong_survivor, self.incoming):
            with self.assertRaisesRegex(ValueError, "different rotation"):
                rotation._rotation(self.incoming, wrong)

    def test_opening_depth_resets_on_second_day(self):
        for slot, depth in ((575, 36), (576, 1)):
            _, proposer, opening = self.batch[slot - 288][:3]
            _, grant = rotation._grant(self.manifests, slot, proposer)
            head = opening
            for _ in range(depth):
                head = keccak(head)
            self.assertEqual(head, blob(grant["opening_head"]))
            with self.assertRaisesRegex(ValueError, "opening chain"):
                rotation._opening(grant, slot, keccak(opening))

    def test_exact_nic_membership(self):
        for slot, other_slot in ((552, 584), (584, 552)):
            idx = slot - 288
            self.assertEqual(rotation._nic(self.rows[idx], self.batch[idx][0]), self.claims[slot])
            other = deepcopy(self.rows[idx])
            other["proofs"]["nic"]["state_proof"] = hx(self.claims[other_slot])
            with self.assertRaisesRegex(ValueError, "proof header"):
                rotation._nic(other, self.batch[idx][0])

    def test_requires_whole_interval_and_opening_window(self):
        with self.assertRaisesRegex(ValueError, "duration"):
            rotation._continuation(self.frames, self.rows[:-1], self.manifests)
        manifests = deepcopy(self.manifests)
        manifests[1]["openings"]["epochs"] = 8
        with self.assertRaisesRegex(ValueError, "opening window"):
            rotation._continuation(self.frames, self.rows, manifests)

    def test_rejects_different_envelope(self):
        item = self.rows[576 - 288]
        for field, error in (("body", "body"), ("header", "header commitments")):
            value = bytearray(blob(item[field], None))
            value[155] ^= 1
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, error):
                rotation._frame(self.manifests, dict(item, **{field: hx(value)}), 576, blob(item["previous_mix"]))
