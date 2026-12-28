"""Runtime attribution and trace consistency checks. No external node."""
import json
import unittest
from unittest.mock import Mock

from eth_abi import decode

from . import trace_runtime as trace


def step(depth, pc, op):
    return {"depth": depth, "pc": pc, "op": op}


class CoverageTest(unittest.TestCase):
    def setUp(self):
        self.coverage = trace.Coverage()
        self.coverage.register("Burst", "0xfa57005b00")
        self.coverage.register("Trial", "0x57fd")
        self.addresses = {"gate": "Burst", "reader": "Trial"}
        self.tree = {"type": "CALL", "to": "gate", "calls": [{"type": "STATICCALL", "to": "reader"}]}
        self.logs = [step(1, 0, "STATICCALL"), step(2, 0, "JUMPI"), step(2, 1, "REVERT"),
                     step(1, 1, "JUMPI"), step(1, 3, "JUMPDEST"), step(1, 4, "STOP")]

    def test_nested_branch_taken_and_fallthrough_stay_separate(self):
        self.coverage.record(self.addresses, self.tree, self.logs)
        self.coverage.record(self.addresses, self.tree, self.logs[:4] + [step(1, 2, "STOP")])
        self.assertEqual(self.coverage.pcs["Burst"], set(range(5)))
        self.assertEqual(self.coverage.edges["Burst"], {(1, 2), (1, 3)})
        self.assertEqual(self.coverage.pcs["Trial"], {0, 1})
        self.assertEqual(self.coverage.edges["Trial"], {(0, 1)})

    def test_page_creation_is_not_verifier_runtime(self):
        self.coverage.register("Initial", "0xf000")
        self.coverage.record(
            {"initial": "Initial"}, {"type": "CALL", "to": "initial", "calls": [{"type": "CREATE"}]},
            [step(1, 0, "CREATE"), step(2, 0, "JUMPI"), step(2, 20, "RETURN"), step(1, 1, "STOP")],
        )
        self.assertEqual(self.coverage.pcs["Initial"], {0, 1})
        self.assertEqual(self.coverage.edges["Initial"], set())

    def test_incomplete_or_unmatched_traces_abort(self):
        for logs in ([], self.logs[:-1], self.logs[:1] + self.logs[3:],
                     self.logs[:1] + [step(3, 0, "STOP")], [step(1, 0, "JUMPI")],
                     [step(1, 0, "STATICCALL"), step(1, 12, "STOP")]):
            with self.subTest(logs=logs), self.assertRaises(ValueError):
                self.coverage.record(self.addresses, self.tree, logs)
        bad = dict(self.tree, calls=[{"type": "CALL", "to": "reader"}])
        with self.assertRaisesRegex(ValueError, "call trace mismatch"):
            self.coverage.record(self.addresses, bad, self.logs)
        with self.assertRaisesRegex(ValueError, "unknown runtime"):
            self.coverage.record({}, self.tree, self.logs)
        with self.assertRaisesRegex(ValueError, "runtime changed"):
            self.coverage.register("Burst", "0x00")

    def test_replay_drift_never_counts_as_coverage(self):
        output = {"gas": 123, "failed": False, "returnValue": "0x", "structLogs": self.logs}
        for change in ({"gas": 124}, {"failed": True}, {"returnValue": "0x01"}):
            observer = trace.Observed(Mock(return_value=dict(output, **change)), self.coverage)
            observer.addresses = self.addresses
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "step replay"):
                observer.steps({"to": "gate"}, "0x10", self.tree, False, "0x", 123)
        self.assertFalse(any(self.coverage.pcs.values()))

    def test_mined_replay_uses_parent_state_and_actual_call_tree(self):
        req = {"from": "sender", "to": "gate", "data": "0x00"}
        tree = {**self.tree, "from": "sender", "input": "0x00", "gasUsed": "0x7b"}
        receipt = {"transactionHash": "tx", "blockNumber": "0x11", "transactionIndex": "0x0",
                   "gasUsed": "0x7b", "status": "0x1", "contractAddress": None}
        steps = {"gas": 123, "failed": False, "returnValue": "0x", "structLogs": self.logs}
        block = {"transactions": ["tx"], "timestamp": "0x1234"}
        rpc = Mock(side_effect=["tx", receipt, tree, block, steps])
        observer = trace.Observed(rpc, self.coverage)
        observer.addresses = self.addresses
        tx = observer("eth_sendTransaction", req)
        self.assertEqual(observer("eth_getTransactionReceipt", tx), receipt)
        rpc.assert_any_call("debug_traceTransaction", tx, trace.TREE)
        options = dict(trace.STEPS, blockOverrides={"time": "0x1234", "number": "0x11"})
        rpc.assert_called_with("debug_traceCall", req, "0x10", options)
        self.assertEqual(self.coverage.transactions, 1)
        self.assertEqual(self.coverage.edges["Trial"], {(0, 1)})

    def test_tracer_failure_cannot_pass_as_a_refused_read(self):
        error = ValueError({"code": 3, "data": "0x" + trace.selector("InvalidProof()").hex()})
        observer = trace.Observed(Mock(side_effect=[error, error]), self.coverage)
        with self.assertRaisesRegex(RuntimeError, "eth_call trace failed"):
            trace.expect_error(lambda: observer("eth_call", {"to": "gate"}, "latest"), "InvalidProof")

    def test_report_is_sorted_and_bound_to_deployed_code(self):
        for name in set(trace.NAMES) - {"Burst", "Trial"}:
            self.coverage.register(name, "0x00")
        self.coverage.record(self.addresses, self.tree, self.logs)
        report = json.loads(json.dumps(self.coverage.report("choice")))
        gate = report["contracts"]["Burst"]
        self.assertEqual(gate["runtimeSha256"], trace.digest(bytes.fromhex(gate["runtime"][2:])))
        self.assertEqual(gate["pcs"], [0, 1, 3, 4])
        self.assertEqual(gate["edges"], [[1, 3]])
        self.assertEqual(report["contracts"]["Initial"]["pcs"], [])

    def test_keccak_calls_use_exact_format_lengths_and_custom_error(self):
        calls = []

        def rpc(method, req, block):
            self.assertEqual((method, req["to"], block), ("eth_call", "module", "latest"))
            data = bytes.fromhex(req["data"][2:])
            for name, value in (("GKR_SCALARS()", 876), ("GKR_BYTES()", 14016)):
                if data == trace.selector(name):
                    calls.append(name)
                    return "0x" + trace.word(value).hex()
            self.assertEqual(data[:4], trace.selector("verifyGkr(bytes32,bytes)"))
            _, packet = decode(["bytes32", "bytes"], data[4:])
            calls.append(len(packet))
            raise ValueError({"code": 3, "data": "0x" + trace.selector("InvalidProof()").hex()})

        trace.keccak_abi(rpc, "module")
        self.assertEqual(calls, ["GKR_SCALARS()", "GKR_BYTES()", 14015, 14017])
