"""Exercise native timing, the two checked records and tentative history reuse."""

import json
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from eth_abi import decode, encode
from eth_abi.exceptions import DecodingError
from eth_hash.auto import keccak

from . import clock_pair, compact, delay_pair, delayed
from . import delayed_delivery as live
from . import delayed_summary as costs
from .sepolia import raw


def example():
    """Small table of archived boundary fields, without pretending to supply signatures."""
    b = delayed.Builder.__new__(delayed.Builder)
    day = 20746
    b.records = {
        86: {"epoch": 86, "height": 688, "root": "E", "slot": 688, "seenAtSlot": 712, "seenAtHeight": 708}
    }
    b.lists = {day: {"w": 6, "x": 6, "f": 0}}
    b.cache = {
        688: {"height": 688, "day": day, "root": "E", "slot": 688},
        707: {"height": 707, "day": day, "finalizedEpoch": 85},
        708: {"height": 708, "day": day, "epoch": 89, "finalizedEpoch": 86, "finalizedRoot": "E"},
        713: {"height": 713, "day": day, "currTargetWeight": 4},
        714: {"height": 714, "day": day, "epoch": 90, "bits": 14},
        721: {"height": 721, "day": day, "prevTargetWeight": 5},
        722: {"height": 722, "day": day, "epoch": 91, "bits": 14},
    }
    b.boundary = lambda e, **kw: (b.row({89: 708, 90: 714, 91: 722}[e]), bytes([e]))
    return b


class Selection(TestCase):
    def test_late_vote_only_qualifies_at_second_transition(self):
        b = example()
        r = b.records[86]
        for slot in (712, 719, 720, 727):
            self.assertEqual(live.screen({"slot": slot}, b, r), "wait")
        self.assertIsNone(live.screen({"slot": 728}, b, r))
        _, _, chain, _, weight = b.plan(86)
        self.assertEqual([v["height"] for v in chain], [708, 714, 722])
        self.assertEqual(weight, 5)
        b.cache[721]["prevTargetWeight"] = 4
        self.assertEqual(live.screen({"slot": 728}, b, r), "no native endorsement")
        b.cache[713]["currTargetWeight"] = 5
        b.cache[714]["bits"] |= 1
        self.assertEqual(len(b.plan(86)[2]), 2)

    def test_wrong_target_parent_and_boundary(self):
        for height, change, reason in (
            (708, {"finalizedRoot": "other"}, "different realization"),
            (707, {"finalizedEpoch": 86}, "different parent"),
            (722, {"bits": 1}, "missing native justification bit"),
            (714, {"day": 20747}, "support crosses a day"),
        ):
            b = example()
            b.cache[height].update(change)
            with self.subTest(height=height), self.assertRaisesRegex(ValueError, reason):
                b.plan(86)

    def test_skipped_start_and_day_change_are_explicit_refusals(self):
        for change, reason in (
            ({"slot": 687}, "skipped-selected-start"),
            ({"seenAtSlot": 713}, "unsupported-realization"),
            ({"seenAtSlot": 728}, "unsupported-realization"),
            ({"epoch": 358, "slot": 2864, "seenAtSlot": 2880}, "cross-day"),
        ):
            record = dict(example().records[86], **change)
            self.assertEqual(live.screen({"slot": 3000}, None, record), reason)

    def test_retained_and_pruned_checkpoint_shapes(self):
        self.assertEqual(delayed.checkpoint_key({}, 86, 88), b"")
        key = delayed.key(0x0C18, 86)
        for bit in (0, 1, 2):
            value = bytes(503) + raw(key) + bytes([bit])
            witness = {key: compact.hx(value)}
            if bit == 2:
                with self.assertRaisesRegex(ValueError, "checkpoint opening"):
                    delayed.checkpoint_key(witness, 86, 89)
            else:
                self.assertEqual(delayed.checkpoint_key(witness, 86, 89), value if bit else b"")


class Refresh(TestCase):
    @patch.object(live.stream, "unchanged")
    @patch.object(live.stream, "validate")
    @patch.object(live, "Builder")
    def test_rebuild_only_unfinalized_tail(self, make, *_):
        prior = {"publication": 7, "branch": 0, "finalizedHeight": 5}
        old = SimpleNamespace(
            records={2: "same"},
            count=8,
            levels=[list(range(width)) for width in (8, 4, 2, 1)],
            cache={5: "old-final", 6: "abandoned", 8: "abandoned"},
        )
        snap = deepcopy(old)
        tip = json.dumps({"publication": 8, "branch": 1, "finalizedHeight": 7, "height": 9})
        current = make.return_value
        current.records = {2: "same", 3: "new"}
        _, result = live.refresh(Path("."), tip, (prior, old))
        self.assertEqual(result.count, 5)
        self.assertEqual(result.cache, {5: "old-final"})
        self.assertEqual([len(v) for v in result.levels], [5, 2, 1])
        result.levels[0].append("new")
        self.assertEqual(old, snap)
        for change in ({"publication": 8}, {"branch": 2}, {"finalizedHeight": 8}):
            with self.assertRaisesRegex(ValueError, "replaced finality"):
                live.refresh(Path("."), tip, (dict(prior, **change), old))
        current.records[2] = "replacement"
        with self.assertRaisesRegex(ValueError, "replaced finality"):
            live.refresh(Path("."), tip, (prior, old))


class Pairs(TestCase):
    def test_exact_earlier_record_and_transition(self):
        for e in delay_pair.CASES:
            body = delay_pair.fixture(e).read_bytes()
            fields = delay_pair.parse(body, e)
            self.assertEqual(encode(clock_pair.TYPES, fields), body)
            for wrong in (body + bytes(32), body[:-32]):
                with self.assertRaises((ValueError, DecodingError)):
                    delay_pair.parse(wrong, e)
            with self.assertRaises(ValueError):
                delay_pair.parse(body, 173 - e)
            for index in (3, 4, 5):
                changed = list(fields)
                changed[index] = fields[index][:-1] + bytes([fields[index][-1] ^ 1])
                with self.subTest(e=e, field=index), self.assertRaises(ValueError):
                    delay_pair.parse(encode(clock_pair.TYPES, changed), e)

    def test_frozen_measurements_match_cold_e86_calldata(self):
        report = compact.read(costs.SUMMARY)
        self.assertEqual(report["totals"], costs.totals(report["updates"]))
        self.assertEqual(report["recordsSha256"], delay_pair.RECORDS)
        self.assertEqual([x["epoch"] for x in report["updates"]], list(costs.EPOCHS))
        start, payload = decode(
            [delayed.wire.START, "bytes"], costs.SUMMARY.with_name("delayed.abi").read_bytes()
        )
        pair = delay_pair.parse(delay_pair.fixture(86).read_bytes(), 86)
        self.assertEqual((start, payload), (pair[0], pair[2]))
        data = keccak(b"advance(bytes)")[:4] + encode(["bytes"], [payload])
        tx = report["updates"][0]
        self.assertEqual((tx["size"], tx["calldata"]), (len(data), compact.hx(keccak(data))))
        self.assertEqual([v["ageAtSupportSeconds"] for v in report["updates"][:2]], [1200, 1440])
