"""Receipt checks for the two private SHS runners using checked ABI inputs."""

from dataclasses import replace
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from eth_abi import decode, encode

from . import shs_cost as cost
from . import shs_link_cost as link
from .daily_cost import hx
from .sepolia import raw
from .shs_frames_test import row

TRIAL = cost.REGISTERED


class ReceiptTests(TestCase):
    @classmethod
    def setUpClass(cls):
        data = cost.fixed(TRIAL.prefix.with_name("suffix-02.abi"), TRIAL.bundle_sha)
        cls.frames = decode(cost.BUNDLE, data)[2]

    def test_mixed_inputs_stop_before_any_local_submission(self):
        for trial in (replace(TRIAL, prefix=cost.PREFIX), replace(TRIAL, registration_sha="0" * 64)):
            lab = Mock()
            with self.assertRaisesRegex(ValueError, "different frozen input"):
                cost.install(lab, trial=trial)
            lab.push.assert_not_called()
        for runner in (cost, link):
            replay = runner.replay if runner is cost else runner.run
            with (
                patch.object(runner, "chain") as chain,
                self.assertRaisesRegex(ValueError, "different frozen input"),
            ):
                replay(Path("."), TRIAL.prefix, trial=TRIAL)
            chain.assert_not_called()

    def retry_lab(self, *, after=b"state", **change):
        winner = dict(accepted=True, seat=2, preview=1, calldata="same", sender="B")
        loser = dict(accepted=False, calldata="same", sender="A")
        lab = Mock(receipts=[winner])
        lab.call.return_value = after
        lab.push.side_effect = lambda *args, **kwargs: lab.receipts.append({**loser, **change})
        return lab

    def test_duplicate_must_use_the_previewing_sender_and_same_payload(self):
        for change in ({}, dict(sender="B"), dict(calldata="different"), dict(accepted=True)):
            lab = self.retry_lab(**change)
            if change:
                with self.assertRaisesRegex(ValueError, "wrong duplicate result"):
                    cost.repeat(lab, "ShsLink", b"proof", "BadSequence()", b"state")
            else:
                cost.repeat(lab, "ShsLink", b"proof", "BadSequence()", b"state")
            lab.push.assert_called_once_with("ShsLink", "advance", b"proof", seat=1, refused="BadSequence()")

    def test_repeat_cannot_change_the_accepted_checkpoint(self):
        lab = self.retry_lab(after=b"other")
        with self.assertRaisesRegex(ValueError, "wrong duplicate result"):
            cost.repeat(lab, "ShsRelay", b"proof", "WrongSuccessor()", b"state")

    def test_finalized_metadata_matches_native_schedule_roster_and_history(self):
        frame = self.frames[8]
        e, f = row(frame), frame[0]
        root = raw(e["root"])
        digest = raw(e["proofs"]["state_commitment"])
        snapshot = (f[0], root, digest, 37, 296, 296, f[3], 2, f[16], f[11], f[15], 2)
        cost.check_snapshot(snapshot, f, root, 2)
        for i, field in enumerate(snapshot):
            other = field + 1 if isinstance(field, int) else bytes([field[0] ^ 1]) + field[1:]
            changed = (*snapshot[:i], other, *snapshot[i + 1 :])
            with self.subTest(field=i), self.assertRaisesRegex(ValueError, "different native checkpoint"):
                cost.check_snapshot(changed, f, root, 2)

    def test_direct_receipts_use_only_the_votes_included_before_each_boundary(self):
        incoming = decode(cost.LAYOUT, cost.fixed(TRIAL.prefix, TRIAL.prefix_sha))[2]
        weights = [e[-1] for e in incoming]
        frames = self.frames
        rows = [row(f) for f in frames]
        for i in (24, 32, 40):
            voters = {f[5] for f in frames[i - 7 : i] if f[6]}
            before = sum(weights[voter] for voter in voters)
            late = frames[i]
            including_late = before + (weights[late[5]] if late[6] else 0)
            rows[i].update(
                before=dict(current_weight=before),
                after=dict(previous_weight=including_late, finalized=dict(root=rows[i - 16]["root"])),
            )
        self.assertEqual([rows[i]["before"]["current_weight"] for i in (24, 32, 40)], [89000, 87500, 88000])
        self.assertEqual([rows[i]["after"]["previous_weight"] for i in (24, 32, 40)], [89000, 106500, 106500])
        packed = cost.fixed(TRIAL.prefix.with_name("links-02.abi"), link.REGISTERED_LINK_SHA)
        starts, epochs, packets = decode(link.RUNS, packed)
        for index in (1, 3):
            previous, epoch = starts[index], epochs[index]
            i = epoch * 8 - 288
            e, target, terminal = [rows[i + j] for j in (0, 16, 24)]
            f = frames[i][0]
            digest = raw(e["proofs"]["state_commitment"])
            state = (f[0], raw(e["root"]), digest, epoch, f[2], f[2], f[3], f[1], f[16], f[11], f[15], 3)
            reply = encode([cost.STATE], [state])
            lab = Mock(addresses={"ShsLink": "local"}, receipts=[dict(tx="tx", block="block")])
            lab.call.return_value = reply

            def event(n, topics, types, values):
                return dict(
                    address="local",
                    removed=False,
                    logIndex=hex(n),
                    transactionHash="tx",
                    blockHash="block",
                    topics=topics,
                    data=hx(encode(types, values)),
                )

            support = target["before"]["current_weight"]
            endorsing = terminal["before"]["current_weight"]
            logs = [
                event(
                    0, [link.ENDORSED, e["root"], target["root"]], ["uint64", "uint64"], [support, endorsing]
                ),
                event(
                    1,
                    [link.ADVANCED, e["root"], hx(f[2].to_bytes(32, "big"))],
                    ["bytes32", "uint64"],
                    [digest, f[3]],
                ),
            ]
            with self.subTest(epoch=epoch):
                self.assertEqual(
                    link.check_result(lab, packets[index], reply, logs, rows, previous, epoch), state
                )
                self.assertEqual(
                    (lab.receipts[0]["support"], lab.receipts[0]["endorsing"]), (support, endorsing)
                )
                logs[0]["data"] = hx(
                    encode(["uint64", "uint64"], [support, terminal["after"]["previous_weight"]])
                )
                with self.assertRaisesRegex(ValueError, "different native event"):
                    link.check_result(lab, packets[index], reply, logs, rows, previous, epoch)
