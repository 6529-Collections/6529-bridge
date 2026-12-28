"""Local arithmetic and fixture consistency. No RPC or signing."""

import json
from unittest import TestCase

from .inputs import FORK_REVISION, TRIAL_SHA, delayed_summary, fork_totals, load_records, sealed, snapshot
from .model import (ETH, Terms, affordable, analyze, annual, charge, coverage, decisions,
                    duplicate, offer, stats, windows)


def row(epoch, start=0):
    return dict(action="advance", epoch=epoch, start=start, end=epoch*8, root=str(epoch), supportSlot=(epoch+3)*8,
                supportEpoch=epoch+3, targetEpoch=epoch+2, target=(epoch+2)*8, gas=100_000, size=100,
                nonzero=50, calldata="0x00", active=6, weight=5, proofBytes=32,
                buildMs=2.5, submitMs=50, tx=str(epoch))


def stream():
    record = dict(slot=16, height=16, root="2", epoch=2, seenAtHeight=32, seenAtSlot=32)
    records = load_records(json.dumps(record).encode(), 56)
    pin = json.loads(delayed_summary.SUMMARY.read_bytes())["bootstrap"]
    header = dict(event="start", bootstrap=pin, deployment=[])
    tx = dict(event="accepted", epoch=2, seat=1, headerSlot=48, seenAt=32, transaction=row(2))
    return records, [header, tx]


def events(items):
    return "\n".join(map(json.dumps, items)).encode()


class DelayedCosts(TestCase):
    def test_checked_reference_totals_and_simultaneous_support(self):
        fixture = json.loads(delayed_summary.SUMMARY.read_bytes())
        self.assertEqual(fixture["totals"], dict(gas=84_695_528, size=439_144, duplicateGas=13_242_970))
        updates = fixture["updates"]
        self.assertEqual([r["epoch"] for r in updates if r["supportSlot"] == 864], [102, 103])

    def test_snapshot_is_bound_to_native_records(self):
        records, items = stream()
        result = snapshot(events(items), records, 56)
        self.assertEqual(result["updates"][0]["observedSlot"], 48)
        self.assertIsNone(stats(result["updates"])["duplicate_gas"])
        self.assertEqual(duplicate(result["updates"][0]), 23500)
        with self.assertRaises(ValueError):
            snapshot(events(items + [items[1]]), records, 56)
        items[1]["transaction"]["root"] = "wrong"
        with self.assertRaises(ValueError):
            snapshot(events(items), records, 56)
        with self.assertRaises(ValueError):
            sealed(delayed_summary.SUMMARY, "0"*64)

    def test_held_back_capture_and_finality(self):
        records, items = stream()
        result = snapshot(events(items), records, 56)
        p = Terms(finality_s=100)
        measure = windows(result, p, 0, [1800])[0]["stages"]
        self.assertEqual(measure["supported"]["seconds"], 480)
        self.assertEqual(measure["finalized"]["seconds"], 319)
        self.assertEqual(measure["from_observation"]["seconds"], 79)

    def test_interval_union_not_sum(self):
        intervals = [(10, 0), (10, 5), (20, 10), (50, 35)]
        use = coverage(intervals, 0, 60, 25, 5)
        self.assertEqual(use["seconds"], 25)
        self.assertEqual(use["longest_gap"], 20)
        self.assertEqual(coverage(intervals, 50, 60, 10, 10)["seconds"], 0)

    def test_eligibility_ends_before_the_observer_catches_up(self):
        records, items = stream()
        result = snapshot(events(items), records, 56)
        result["updates"].append(dict(row(3, start=16), observedSlot=56))
        case = analyze(result, [dict(wrapper_gas=100)], Terms(pay_age_s=800, finality_s=10),
                       [10**9], [0], [1500], 0)["cases"][0]
        paid = case["sample"]
        late = case["sample_from_observation"]
        self.assertEqual(paid["counts"], {"now": 2})
        self.assertEqual(paid["credits_wei"], paid["routine_wei"] + paid["user_wei"])
        self.assertGreater(paid["paid_windows"][0]["seconds"], 0)
        self.assertEqual(late["counts"], {"expired": 2})
        self.assertEqual(late["paid_windows"][0]["seconds"], 0)
        self.assertEqual(late["operating_wei"], 0)

    def test_exact_time_boundaries_and_missed_credit(self):
        p = Terms(cap_wei=900, topup_wei=50)
        self.assertEqual(offer(0, 240, 1770, p), 50)
        self.assertEqual(offer(0, 240, 1771, p), 0)
        self.assertEqual(offer(0, 480, 2010, p), 230)
        self.assertEqual(affordable(0, 480, 1930, 230, p), 2010)
        self.assertIsNone(affordable(0, 480, 1930, 231, p))
        self.assertIsNone(affordable(0, 480, 2011, 1, p))
        self.assertGreater(offer(0, 480, 2010, p), offer(240, 480, 2010, p))
        self.assertIsNone(affordable(0, 480, 1930, 51, Terms(cap_wei=0, topup_wei=50)))

    def test_race_and_skipped_bootstrap_charge(self):
        tx = row(86)
        p = Terms(preparation_wei=50, per_hour_wei=3600*1_000_000)
        gas, fixed, fee = charge(tx, p, 1, 2, 100)
        self.assertEqual(gas, 100000 + 100 + 50460 + 2*23500)
        self.assertEqual(fixed, (2500 + 50)*3)
        self.assertEqual(fee, gas + fixed)
        sample = decisions([tx, row(87), row(364)], p, ETH, 1, 0, cold_extra=33)
        self.assertEqual(sample["decisions"][1]["cold_proxy_gas"], 33)
        self.assertEqual(sample["counts"]["no_handover"], 1)
        self.assertEqual(sample["credits_wei"], 0)

    def test_annual_integer_arithmetic(self):
        result = annual([row(86)], Terms(), 123456789, 1, 10, 15)
        self.assertEqual(result["gap_s"], {960: 72, 720: 24})
        self.assertEqual(result["requested"], 35040)
        self.assertIs(type(result["operator_net_wei"]), int)
        self.assertEqual(result["operator_outlay_wei"], result["requested"] * result["required_flat_wei"])
        self.assertEqual(result["illustrative_credits_wei"], result["routine_wei"] + result["user_wei"])
        with self.assertRaises(ValueError):
            Terms(procurement_s=-1)
        with self.assertRaises(ValueError):
            annual([row(86)], Terms(), 0, 1, 1, 15)

    def test_only_paired_fork_inputs(self):
        tx = row(86)
        fork = dict(fork="amsterdam", revision=FORK_REVISION, sourceSha256=TRIAL_SHA,
                    bootstrap=json.loads(delayed_summary.SUMMARY.read_bytes())["bootstrap"],
                    rows=[dict(tx, action=kind, limit=16000000) for kind in ("advance", "duplicate")])
        self.assertEqual(fork_totals(dict(updates=[tx]), fork)["duplicate_gas"], 100000)
        fork["rows"][1]["calldata"] = "other"
        with self.assertRaises(ValueError):
            fork_totals(dict(updates=[tx]), fork)
