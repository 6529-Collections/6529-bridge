"""Local synthetic state-tree tests. No claims about signing or consensus replay."""

import unittest
from dataclasses import replace

from eth_abi import encode
from eth_hash.auto import keccak

from finality.codec import hx
from identity.verify import member
from reader.codec import u
from research.r20.model import commitment, snapshot
from tools.r19.native_relay import STATE
from tools.r19.shs_frames import unpack

from . import compare, examples, open_finalized
from .opening import member_v2


def words(proof):
    raw = encode(["bytes32", STATE], [keccak(b"6529.State.v2"), unpack(proof[38:458])])
    return [raw[i : i + 32] for i in range(0, len(raw), 32)]


def flip(raw, index):
    return raw[:index] + bytes([raw[index] ^ 1]) + raw[index + 1 :]


class OpeningTests(unittest.TestCase):
    def setUp(self):
        self.t = examples()["changed-account"]
        self.key = self.t.key
        self.roster_key = bytes.fromhex("0c17") + u(self.t.current.day, 4)
        self.values = {self.key: compare(self.t).v2, self.roster_key: self.t.current.ce}
        self.snap = snapshot(self.t, 264, self.values, through=287)

    def args(self, snap):
        # Substitute a pre-pinned observation for the finality verifier in unit tests.
        return {
            "observation": snap.observed,
            "accepted": commitment(snap.observed),
            "plan_proof": snap.prove(self.key),
            "roster_proof": snap.prove(self.roster_key),
            "expected": self.t.expected,
            "entries": self.t.current.entries,
            "network": self.t.network,
        }

    def test_matching_proofs(self):
        data = self.args(self.snap)
        self.assertEqual(open_finalized(**data), compare(self.t).current)
        proof = data["plan_proof"]
        self.assertEqual(
            member_v2(proof, proof[6:38], words(proof), self.key), self.values[self.key]
        )
        with self.assertRaises(ValueError):
            member(hx(proof), proof[6:38], words(proof), self.key)
        # CAP_INACTIVE comes from a matching authenticated 0c17 in this model.
        t = examples()["cap-inactive"]
        snap = snapshot(
            t,
            264,
            {self.key: compare(t).v2, self.roster_key: t.current.ce},
            through=287,
        )
        data = self.args(snap) | {"expected": t.expected, "entries": t.current.entries}
        self.assertEqual(open_finalized(**data).roster.flags, 1)

    def test_mixed_roots_and_wrong_context(self):
        data = self.args(self.snap)
        late = snapshot(self.t, 265, self.values, through=287)
        for wrong in (
            {"accepted": bytes(32)},
            {"accepted": commitment(late.observed)},
            {"network": bytes(32)},
            {"verifier_version": 21},
            {"slot_ms": 30000},
            {"plan_proof": late.prove(self.key)},
            {"roster_proof": late.prove(self.roster_key)},
            {"expected": replace(self.t.expected, activation_slot=289)},
            {"entries": self.t.previous.entries},
        ):
            with self.assertRaises(ValueError):
                open_finalized(**(data | wrong))

    def test_skipped_checkpoint_slot(self):
        # Epoch 34 starts at 272. Its realized checkpoint carries the last
        # actual block's fields, including the epoch of its slot.
        data = self.args(snapshot(self.t, 271, self.values, through=287))
        selected, *support = data["observation"]
        for epoch in (33, 34, 36):
            observation = (selected[:3] + (epoch,) + selected[4:], *support)
            data.update(observation=observation, accepted=commitment(observation))
            if epoch == 34:
                self.assertEqual(open_finalized(**data), compare(self.t).current)
            else:
                with self.assertRaises(ValueError):
                    open_finalized(**data)

    def test_unfinalized_or_late(self):
        for wrong in (
            snapshot(self.t, 263, self.values, through=287),
            snapshot(self.t, 264, self.values, through=287, at=264),
            snapshot(self.t, 264, self.values, through=279, at=280),
            snapshot(self.t, 264, self.values, through=288),
            snapshot(self.t, 264, self.values, through=288, at=288),
            snapshot(self.t, 264, self.values, through=287, voting=self.t.current.root),
            snapshot(self.t, 288, self.values),
        ):
            with self.assertRaises(ValueError):
                open_finalized(**self.args(wrong))

    def test_unpinned_rule_one(self):
        # A different native rule is only valid for an explicitly pinned trial.
        value = self.values[self.key]
        values = self.values | {self.key: value[:112] + u(1, 4) + value[116:]}
        snap = snapshot(self.t, 264, values, through=287, rule=1)
        args = self.args(snap) | {"expected": replace(self.t.expected, rule_version=1)}
        with self.assertRaisesRegex(ValueError, "wrong origin"):
            open_finalized(**args)

    def test_inconsistent_values_even_under_a_matching_state(self):
        v2 = self.values[self.key]
        for values in (
            {self.key: self.t.value, self.roster_key: self.t.current.ce},
            {self.key: v2},
            {self.roster_key: self.t.current.ce},
            self.values | {self.key: v2[:-1]},
            self.values | {self.key: v2 + b"x"},
            self.values | {self.key: flip(v2, 48)},
            self.values | {self.key: flip(v2, 147)},
            self.values | {self.key: flip(v2, 179)},
            self.values | {self.key: flip(v2, 44)},
            self.values | {self.roster_key: self.t.previous.ce},
            self.values | {self.roster_key: flip(self.t.current.ce, 3)},
            self.values | {self.roster_key: self.t.current.ce + b"x"},
            self.values | {self.roster_key: flip(self.t.current.ce, 100)},
        ):
            with self.assertRaises(ValueError):
                open_finalized(**self.args(snapshot(self.t, 264, values, through=287)))

    def test_native_proof_encodings(self):
        proof = self.snap.prove(self.key)
        state = words(proof)
        for wrong in (
            proof[:457],
            proof[:-1],
            proof + b"\0",
            *(
                flip(proof, i)
                for i in (
                    0,
                    5,
                    6,
                    38,
                    458,
                    459,
                    467,
                    499,
                    506,
                    509,
                    513,
                    517,
                    700,
                    725,
                    727,
                    730,
                    764,
                    len(proof) - 1,
                )
            ),
            proof[:-32] + bytes(32),
        ):
            with self.assertRaises(ValueError):
                member_v2(wrong, proof[6:38], state, self.key)
        with self.assertRaises(ValueError):
            member_v2(proof, proof[6:38], state, self.roster_key)
