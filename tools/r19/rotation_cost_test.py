"""Offline receipt controls for the two Trial 03 routes using the pinned ABIs."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from eth_abi import decode, encode

from . import rotation_cost as cost
from . import rotation_links, shs_frames
from .daily_cost import hx
from .sepolia import calldata, raw
from .shs_frames_test import row


class RotationMeterTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batch, *claims = decode(cost.frames.SUFFIX, cost.fixture("suffix"))
        cls.setups = tuple(decode([cost.prefix.SETUP], cost.fixture(name))[0] for name in ("day1", "day2"))
        cls.claims = dict(zip((552, 584), claims, strict=True))

    def synthetic(self):
        rows = [row(f) for f in self.batch]
        for r in rows:
            for v in r["votes"]:
                (day, roster, grants), *_ = self.setups[int(v["slot"] >= 576)]
                v["roster_root"] = hx(roster)
                v["duty"]["key_id"] = hx(grants[v["index"]][0])
        return cost.Trial(
            dict(suffix=dict(blocks=rows)),
            (),
            (),
            (),
            (),
            self.setups,
            self.batch,
            self.claims,
            {f[0][2]: f[0] for f in self.batch},
            b"",
            b"",
        )

    def test_both_routes_refuse_unchecked_source_before_anvil(self):
        for direct in (False, True):
            with patch.object(cost, "chain") as local, self.assertRaises(FileNotFoundError):
                cost.run(Path("fixtures/r19/shs"), Path("."), direct=direct)
            local.assert_not_called()

    def test_all_329_signed_slots_once_with_separate_carried_vote(self):
        t = self.synthetic()
        spans = cost.batches()
        self.assertEqual(len(spans), 42)
        self.assertEqual(spans[35:38], [(568, 575), (576, 576), (577, 584)])
        expected = []
        for first, last in spans:
            packed = cost.evidence(t, first, last)
            self.assertLessEqual(len(packed), 131072)
            (batch,) = decode([shs_frames.FRAME + "[]"], packed)
            expected.extend(batch)
            duty_days = {int((f[0][2] - 1) >= 576) for f in batch if f[6]}
            self.assertEqual(duty_days, {int(first > 576)})
        self.assertEqual(tuple(expected), self.batch)

    def test_missing_vote_and_cross_day_accounting(self):
        t = self.synthetic()
        self.assertEqual(cost.voters(t, 38, 312), (31, 88000))
        self.assertEqual(cost.voters(t, 71, 575), (55, 90000))
        self.assertEqual(cost.voters(t, 71, 576), (63, 106500))
        self.assertEqual(cost.voters(t, 72, 576), (0, 0))
        self.assertEqual(cost.voters(t, 72, 584), (31, 90000))
        old, new = [s[2] for s in self.setups]
        self.assertEqual((old[3][3], old[3][-1]), (new[2][3], 16500))
        self.assertEqual(new[3][-1], 17500)
        self.assertEqual(new[0][-1] - old[0][-1], 2500)
        (vote,) = t.row(576)["votes"]
        vote["roster_root"] = hx(self.setups[1][0][1])
        with self.assertRaisesRegex(ValueError, "different vote assignment"):
            cost.voters(t, 71, 576)

    def test_default_constructor_uses_only_compiled_bytecode(self):
        artifacts = cost._Artifacts()
        for name in (cost.ROSTER, cost.OPENINGS):
            original = dict(abi=[], bytecode=dict(object="0x6000"))
            artifacts[name] = original
            self.assertEqual(calldata(artifacts[name], "constructor"), "0x6000")
            self.assertEqual(original["abi"], [])

    def test_prague_limits_include_constructor_arguments_and_runtime(self):
        item = dict(
            abi=[dict(type="constructor", inputs=[dict(type="bytes32")])],
            bytecode=dict(object="0x" + "00" * (49152 - 32)),
            deployedBytecode=dict(object="0x" + "00" * 24576),
        )
        self.assertEqual(cost.require_fit("local", item, [bytes(32)]), (49152, 24576))
        for field in ("bytecode", "deployedBytecode"):
            other = {**item, field: dict(object=item[field]["object"] + "00")}
            with self.assertRaisesRegex(ValueError, "exceeds Prague deployment limits"):
                cost.require_fit("local", other, [bytes(32)])

    def test_read_requires_signed_height_and_exact_nic_record(self):
        t = self.synthetic()
        lab = Mock(receipts=[{}])
        value = bytes.fromhex("07040001") + (36).to_bytes(16, "big") + (1).to_bytes(8, "big")
        lab.push.return_value = (encode(["bool", "bytes"], [True, value]), [])
        cost.read_nic(lab, t, 584)
        read, stale = lab.push.call_args_list
        self.assertEqual(
            read.args, (cost.FACTS, "value", raw(t.row(584)["root"]), shs_frames.NIC, self.claims[584])
        )
        self.assertEqual(stale.args[-1], self.claims[552])
        self.assertEqual(stale.kwargs["refused"], "WrongBlock()")
        lab.push.return_value = (encode(["bool", "bytes"], [True, value[:-1] + b"\x02"]), [])
        with self.assertRaisesRegex(ValueError, "wrong NIC total"):
            cost.read_nic(lab, t, 552)

    def test_link_spans_use_only_prior_authority_for_the_fix(self):
        t = self.synthetic()
        links = cost.packets()
        self.assertEqual(tuple((start, e) for start, e, _ in links), rotation_links.CASES)
        for start, epoch, data in links:
            if start == 552:
                ((parent, setup, transition, link),) = decode([rotation_links.CROSS], data[1:])
                self.assertEqual(setup, self.setups[1])
                self.assertEqual(transition, self.batch[576 - 288])
                self.assertEqual(parent, raw(t.row(575)["root"]))
            else:
                (link,) = decode([rotation_links.shs_links.LINK], data[1:])
            h = epoch * 8
            expected = range(h + 16, 576 if h == 552 else h + 25)
            self.assertEqual([f[0][2] for f in link[-1]], list(expected))
            self.assertEqual(link[0][0], t.checkpoints[h])

    def test_project_old_authority_and_reject_late_tally_as_endorsement(self):
        t = self.synthetic()
        previous, epoch, data = cost.packets()[0]
        e = t.row(552)
        target = t.row(568)
        target["before"] = dict(current_weight=89000)
        target["after"] = dict(finalized=dict(root=e["root"], epoch=69))
        t.row(575)["after"] = dict(current_weight=90000)
        f = t.checkpoints[552]
        digest = raw(e["proofs"]["state_commitment"])
        state = (f[0], raw(e["root"]), digest, 69, 552, 552, f[3], 2, f[16], f[11], f[15], 5)
        reply = encode([cost.shs.STATE], [state])
        lab = Mock(addresses={cost.LINK: "link"}, receipts=[dict(tx="tx", block="block")])
        lab.call.side_effect = lambda name, method: reply if method == "latest" else cost.shs.ZERO
        logs = []
        for topics, values in (
            ([cost.QUALIFIED, t.row(575)["root"], e["root"]], b""),
            ([cost.ENDORSED, e["root"], target["root"]], encode(["uint64", "uint64"], [89000, 90000])),
            (
                [cost.shs.ADVANCED, e["root"], hx((552).to_bytes(32, "big"))],
                encode(["bytes32", "uint64"], [digest, f[3]]),
            ),
        ):
            logs.append(
                dict(
                    address="link",
                    removed=False,
                    logIndex=hex(len(logs)),
                    transactionHash="tx",
                    blockHash="block",
                    topics=topics,
                    data=hx(values),
                )
            )
        self.assertEqual(cost.direct_events(lab, t, previous, epoch, data, reply, logs), state)
        logs[1]["data"] = hx(encode(["uint64", "uint64"], [89000, 106500]))
        with self.assertRaisesRegex(ValueError, "wrong direct transition events"):
            cost.direct_events(lab, t, previous, epoch, data, reply, logs)

    def test_rejected_transactions_are_charged_separately(self):
        success = dict(stage="to552", gas=51000, size=100, floor=24000, accepted=True)
        retry = dict(stage="duplicate552", gas=24000, size=100, floor=24000, accepted=False)
        bills = cost.totals([success, success, retry])
        self.assertEqual(bills["to552"]["gas"], 102000)
        self.assertEqual(bills["duplicate552"]["gas"], 24000)
        with self.assertRaisesRegex(ValueError, "mixed successful and refused costs"):
            cost.totals([success, dict(retry, stage="to552")])

    def test_equal_endpoints_include_the_handover_and_exclude_reads_and_rejections(self):
        def report(mode):
            linear = mode == cost.RELAY
            stages = [
                "prefix",
                "sharedContracts",
                "relayContract" if linear else "linkContract",
                "readerContract",
                "firstRoster",
                "to552",
                "nic552",
            ]
            if linear:
                stages.append("secondRoster")
            stages.extend(["to584", "nic584", "to592", "staleNic"])
            if linear:
                stages.append("to600")
            receipts = []
            for stage in stages:
                r = dict(
                    stage=stage,
                    action=stage,
                    calldata=stage,
                    gas=100,
                    size=42,
                    floor=80,
                    accepted=stage != "staleNic",
                )
                if stage.startswith("to"):
                    height = int(stage[2:])
                    r.update(
                        finalized=height,
                        root=height,
                        state=height,
                        roster=height,
                        history=height,
                        rule=2 if height == 552 else 3,
                        last=height + (16 if linear else 24),
                    )
                if stage.startswith("nic"):
                    r.update(root=int(stage[3:]), nic=36, raters=1)
                receipts.append(r)
            return dict(mode=mode, sourceSha256="same", receipts=receipts)

        linear = report(cost.RELAY)
        direct = report(cost.LINK)
        comparison = cost.compare(linear, direct)
        self.assertEqual(comparison["through592"]["linear"]["gas"], 400)
        self.assertEqual(comparison["through592"]["direct"]["gas"], 300)
        self.assertEqual(comparison["checkpoints"][1]["linear"]["gas"], 200)
        self.assertEqual(comparison["linearOnly"]["gas"], 100)
        self.assertEqual(comparison["reads"]["linear"]["gas"], 200)
        next(r for r in direct["receipts"] if r["stage"] == "to584")["history"] = "other"
        with self.assertRaisesRegex(ValueError, "different accepted state"):
            cost.compare(linear, direct)

    def test_repeated_signed_frame_is_charged_twice(self):
        t = self.synthetic()
        full = cost.duty_counts(t, (288, 616))
        self.assertEqual((full["frames"], full["votes"], full["signatures"]), (329, 240, 898))
        direct = cost.duty_counts(t, (568, 575), (576, 576), (600, 608), (608, 616))
        self.assertEqual((direct["frames"], direct["votes"], direct["signatures"]), (27, 19, 73))
