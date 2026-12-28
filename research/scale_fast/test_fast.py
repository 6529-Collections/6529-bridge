"""Offline checks for the FastVote comparison. No node or compiler is needed."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

from finality.codec import hx, raw, verify, word
from research.scale_points import sample
from tools.r19 import scale_vote

from . import benchmark, measure


class FrozenInterface(TestCase):
    def test_only_signer_collection_changes(self):
        # Keep eligibility checks, the original MSM body and the final verifier
        # identical even though the reference contract's members are private.
        here = Path(__file__).resolve().parent
        original = (here.parent / "scale_points/PageVote.sol").read_text()
        updated = (here / "FastVote.sol").read_text()
        self.assertEqual(sha256(original.encode()).hexdigest(),
                         "d2408b12a53cb8af4be75ea44bcc73f0c0e82354348f68cdd9197cd31ec1b460")
        head, tail = original.split("    /// Order is the native")
        current, rest = updated.split("    /// Each big-endian")
        self.assertEqual(current.replace("contract FastVote", "contract PageVote"), head)
        _, changed = rest.split("    /// Order is the native")
        self.assertEqual(tail.split("        bytes memory keys = _signers")[0],
                         changed.split("        (bytes memory keys, uint64 count) = _collect")[0])
        self.assertEqual(tail.split("        bytes32 digest =")[1], changed.split("        bytes32 digest =")[1])

    def test_client_alias_does_not_change_the_original_target(self):
        lab = Mock()
        lab.addresses = {"UnitRoster": "roster", "PageVote": "old", "FastVote": "candidate"}
        api = measure._Calls(lab)
        self.assertEqual(api.addresses["PageVote"], "candidate")
        self.assertEqual(lab.addresses["PageVote"], "old")
        api.call("UnitRoster", "complete")
        lab.call.assert_called_with("UnitRoster", "complete")
        api.push("PageVote", "append", 0, b"keys", seat=1, preview=2)
        lab.push.assert_called_with("FastVote", "append", 0, b"keys", seat=1, preview=2)
        api.call("PageVote", "checked", word(9), b"item")
        lab.call.assert_called_with("FastVote", "checked", word(9), b"item")


class RepeatedAggregate(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile, cls.mixes, cls.ballots = sample.load()

    def test_two_copies_of_same_public_vote_still_have_one_participant(self):
        row = self.ballots[65]
        preserved = deepcopy(row)
        ballot = scale_vote.packet(self.profile, row, self.mixes[8])
        # This stand-in checks limb order only. The local Prague test uses
        # actual G2 addition and validates both encodings against each other.
        limbs = [bytes([i])*48 for i in range(1, 5)]
        response = b"".join(bytes(16) + x for x in limbs)
        rpc = Mock(side_effect=[hex(31337), hx(response)])
        repeated = benchmark.doubled(rpc, row)
        expected = b"".join(bytes(16) + ballot.affine[i:i+48] for i in (48, 0, 144, 96))
        rpc.assert_called_with("eth_call", {"to": hx((13).to_bytes(20, "big")), "data": hx(expected*2)}, "latest")
        result = scale_vote.packet(self.profile, repeated, self.mixes[8])
        self.assertEqual(result.affine, limbs[1] + limbs[0] + limbs[3] + limbs[2])
        self.assertEqual(repeated["votes"][0]["counts"], [2])
        self.assertEqual(result.digest, ballot.digest)
        self.assertEqual(result.participants, 1)
        self.assertNotEqual(result.item, ballot.item)
        self.assertEqual(row, preserved)
        idx, = row["votes"][0]["keyIndices"]
        verify([self.profile.entries[idx]] * 2, result.digest, result.item[-96:])

    def test_requires_the_local_chain_and_exact_encoding(self):
        for rpc in (Mock(return_value=hex(1)), Mock(side_effect=[hex(31337), hx(bytes(255))]),
                    Mock(side_effect=[hex(31337), hx(b"\x01" + bytes(255))])):
            with self.subTest(rpc=rpc), self.assertRaises(ValueError):
                benchmark.doubled(rpc, self.ballots[65])

    def test_existing_signature_and_input_stay_pinned(self):
        vote = self.ballots[65]["votes"][0]
        idx, = vote["keyIndices"]
        self.assertEqual(hx(raw(vote["digest"])),
                         "0xdbe8d7ecba58fa379dd2e0a7c5b55988806db90bb5ac5cdcd83a1f3ef90ee07d")
        verify([self.profile.entries[idx]], raw(vote["digest"]), raw(vote["signature"], 96))


class Timing(TestCase):
    def trials(self):
        reports = []
        for n, elapsed in enumerate((55, 101, 42)):
            checks = {api: dict(receiptSha256="same", simulationMs=elapsed//3, inclusionMs=elapsed//2,
                                ballots=dict(gas=100, bytes=32)) for api in ("PageVote", "FastVote")}
            reports.append(dict(size=6, reverse=n == 1, checked=checks,
                                wallMs=dict(PageVote=elapsed, FastVote=elapsed+3)))
        return reports

    def test_medians_exclude_input_and_setup_variation(self):
        measured = benchmark.timing(self.trials())["measurements"]
        self.assertEqual(measured["PageVote"]["median"], dict(wallMs=55, simulationMs=18, inclusionMs=27))
        self.assertEqual(measured["FastVote"]["median"]["wallMs"], 58)
        self.assertEqual(measured["FastVote"]["wallSamplesMs"], [58, 104, 45])

    def test_changed_receipts_or_order_fail_comparison(self):
        for variation in ("receipt", "size", "gas", "order"):
            trials = self.trials()
            if variation == "receipt":
                trials[1]["checked"]["FastVote"]["receiptSha256"] = "other"
            elif variation == "size":
                trials[2]["size"] += 1
            elif variation == "gas":
                trials[1]["checked"]["PageVote"]["ballots"]["gas"] += 100
            elif variation == "order":
                trials[1]["reverse"] = False
            with self.subTest(variation=variation), self.assertRaises(ValueError):
                benchmark.timing(trials)
