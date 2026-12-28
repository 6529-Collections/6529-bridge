"""The measurements should fail on a missing run or a divergent history."""

from unittest import TestCase

from eth_hash.auto import keccak

from .reproduce import costs, estimate, lag, slot_delta, trace
from .reproduce_recovery import recover


class ReproductionTests(TestCase):
    def test_prague_floor_and_costs_exclude_failed_delivery(self):
        self.assertEqual(estimate(b"\x00\x01", 0), 21_050)
        self.assertEqual(estimate(b"\x00\x01", 500), 21_520)
        call = {"address": "fixture", "data": "0x0001", "gas_used": 500, "success": True}
        failed = dict(call, success=False)
        rows = [(failed, []), (call, [])]
        costs_by_result = costs(rows)
        self.assertEqual(len(costs_by_result["calls"]), 2)
        self.assertEqual(costs_by_result["success_bytes"], 2)
        self.assertEqual(costs_by_result["fee_wei_by_gwei"]["10"], 21520 * 10**10)
        with self.assertRaisesRegex(ValueError, "no successful"):
            costs(rows[:1])

    def test_reverted_subtree_and_transient_writes_do_not_count(self):
        def store(old, new):
            return {"storage_change": {"reason": "SSTORE", "had_value": hex(old), "value": hex(new)}}

        arena = [
            {"trace": {"success": True, "steps": [store(0, 2), store(2, 0)]}, "children": [1, 2]},
            {"trace": {"success": False, "steps": [store(0, 1)]}, "children": [3]},
            {"trace": {"success": True, "steps": [store(0, 1)]}, "children": []},
            {"trace": {"success": True, "steps": [store(0, 1)]}, "children": []},
        ]
        self.assertEqual(slot_delta(arena, arena[0]), 1)

    def test_checkpoint_cost_spans_delay_without_charging_the_user_twice(self):
        def item(*events):
            call = {"address": "fixture", "data": "0x", "gas_used": 1000, "success": True}
            logs = [{"address": "fixture", "raw_log": {"topics": ["0x" + keccak(name).hex(), "0x4", "root"]}}
                    for name in events]
            return call, logs

        relay = b"Replayed(uint64,bytes32)"
        accept = b"AcceptedFixture(uint64,bytes32,uint64)"
        rows = [item(relay), item(), item(b"OpenedRoster(uint32,bytes32)"), item(accept, relay), item(relay)]
        report = trace(rows, [item(), item(relay)])
        self.assertEqual(report["setup_relay"]["success_estimated_gas"], 22_000)
        self.assertEqual(report["checkpoint_intervals"], [
            {"epoch": 4, "root": "root", "calls": 3, "bytes": 0, "estimated_gas": 66_000}])
        self.assertEqual(report["remaining_relay_gas"], 22_000)
        self.assertEqual(report["success_estimated_gas"], 110_000)
        self.assertEqual(report["receiver_including_setup"]["success_estimated_gas"], 110_000)
        self.assertEqual(report["other_calls"]["success_estimated_gas"], 22_000)
        self.assertEqual(report["combined_including_setup"]["success_estimated_gas"], 132_000)

    def test_lag_follows_the_finalized_root(self):
        blocks = [dict(slot=slot, root=str(slot), finalizedEpoch=epoch, finalizedRoot=str(2 * epoch))
                  for slot, epoch in [(2, 0), (4, 1), (6, 1), (8, 2)]]
        history = {"rules": {"slotMs": 3600000, "slotsPerEpoch": 2, "testClockOnly": True},
                   "blocks": blocks, "blockCount": 4}
        tx = {"encoded": "0xabcd", "ruUsed": 9, "feePaid": "100000000000000001"}
        blocks[0].update(txCount=2, txs=[tx, tx])
        self.assertEqual(lag(history)["transactions_by_slot"], [
            {"slot": 2, "transactions": 2, "encoded_bytes": 4,
             "ru_used": 18, "native_fee": "200000000000000002"}])
        self.assertEqual(lag(history)["finalized_slot_and_first_head"], [[2, 4], [4, 8]])
        blocks[3]["finalizedRoot"] = "missing"
        with self.assertRaisesRegex(ValueError, "unavailable"):
            lag(history)

    def test_interrupted_receipt_recovery(self):
        report = recover()
        self.assertEqual(report["available_after_ack"], sum(range(1, 32)))
        self.assertEqual(report["first_to_finalized_slots"], 30 * 32)
        self.assertGreater(report["rotation"]["reached_slot"], report["rotation"]["rotated_slot"])
