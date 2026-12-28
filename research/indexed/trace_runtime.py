"""Measure runtime PC and JUMPI hits from pinned packet replays on loopback Anvil.

Anvil's transaction call tracer identifies the actual nested code addresses.
Replay each mined transaction against parent state at its own block time
without retaining stack snapshots or every transaction trace in the node.
Constructor code (including the data pages' CREATE frames) is not runtime.
"""
import argparse
import json
from pathlib import Path

from eth_abi import encode

from .compile_lab import MODULES, build, check, digest
from .replay import local, replay, selector
from .state_machine import START, campaign, expect_error, word


NAMES = (*MODULES, "Initial", "RosterLite", "Trial", "Burst")
CALLS = {"CALL": 0xF1, "STATICCALL": 0xFA, "CREATE": 0xF0}
HALTS = ("STOP", "RETURN", "REVERT")
STEPS = {"disableStack": True, "disableMemory": True, "disableStorage": True, "disableReturnData": True}
TREE = {"tracer": "callTracer"}


class Coverage:
    def __init__(self):
        self.runtime = {}
        self.pcs = {name: set() for name in NAMES}
        self.edges = {name: set() for name in NAMES}
        self.transactions = self.reverted = self.reads = 0

    def register(self, name, code):
        check(code.startswith("0x") and len(code) > 2, "empty runtime")
        raw = bytes.fromhex(code[2:])
        check(self.runtime.setdefault(name, raw) == raw, "runtime changed between replays")

    def record(self, addresses, tree, logs):
        """Join the call tracer's ordered children to each depth increase."""
        def enter(frame):
            if frame["type"] == "CREATE":
                name = None
            else:
                name = addresses.get(frame["to"].lower())
                check(name in NAMES, "unknown runtime address")
            return name, iter(frame.get("calls", []))

        def leave():
            _, children = stack.pop()
            check(next(children, None) is None, "missing child trace")

        check(logs and logs[0]["depth"] == 1 and logs[0]["pc"] == 0, "empty or incomplete trace")
        stack = [enter(tree)]
        previous = None
        for step in logs:
            depth, pc, op = step["depth"], step["pc"], step["op"]
            if depth > len(stack):
                check(depth == len(stack) + 1 and pc == 0, "unexpected call depth")
                child = next(stack[-1][1], None)
                check(child and child["type"] == previous["op"] in CALLS, "call trace mismatch")
                stack.append(enter(child))
            elif depth < len(stack):
                check(depth == len(stack) - 1 and depth > 0 and previous["op"] in HALTS,
                      "unexpected return depth")
                leave()
            elif previous and previous["op"] == "JUMPI" and stack[-1][0]:
                self.edges[stack[-1][0]].add((previous["pc"], pc))
            name = stack[-1][0]
            if name:
                raw = self.runtime[name]
                check(0 <= pc < len(raw), "PC outside runtime")
                if op in CALLS or op == "JUMPI":
                    check(raw[pc] == CALLS.get(op, 0x57), "opcode and runtime disagree")
                self.pcs[name].add(pc)
            previous = step
        check(len(stack) == 1 and previous["op"] in HALTS, "incomplete trace")
        leave()

    def report(self, profile):
        return {
            "profile": profile, "transactions": self.transactions,
            "reverted": self.reverted, "reads": self.reads,
            "contracts": {
                name: {
                    "runtime": "0x" + self.runtime[name].hex(),
                    "runtimeSha256": digest(self.runtime[name]),
                    "pcs": sorted(self.pcs[name]),
                    "edges": sorted(map(list, self.edges[name])),
                }
                for name in NAMES
            },
        }


class Observed:
    """Transparent RPC wrapper for the replayer, restricted to one fresh Anvil."""
    def __init__(self, rpc, coverage):
        self.rpc = rpc
        self.coverage = coverage
        self.addresses = {}
        self.pending = {}

    def __call__(self, method, *params):
        if method == "eth_call":
            return self.read(*params)
        result = self.rpc(method, *params)
        if method == "eth_sendTransaction":
            self.pending[result] = params[0]
        elif method == "eth_getTransactionReceipt" and result is not None:
            self.mined(params[0], result)
        return result

    def read(self, req, block):
        try:
            result = self.rpc("eth_call", req, block)
        except ValueError as exc:
            error = exc.args[0]
            if not isinstance(error, dict) or error.get("code") != 3:
                raise
            self.read_steps(req, block, error["data"], True)
            raise
        self.read_steps(req, block, result, False)
        return result

    def read_steps(self, req, block, output, failed):
        try:
            tree = self.rpc("debug_traceCall", req, block, TREE)
            check(tree.get("output", "0x") == output, "call output mismatch")
            self.steps(req, block, tree, failed, output)
        except ValueError as exc:
            # A tracer failure must never satisfy a contract error expectation.
            raise RuntimeError("eth_call trace failed") from exc
        self.coverage.reads += 1

    def mined(self, tx, receipt):
        req = self.pending.pop(tx)
        block = int(receipt["blockNumber"], 16)
        check(receipt["transactionHash"] == tx and int(receipt["transactionIndex"], 16) == 0,
              "expected one transaction per Anvil block")
        if receipt["contractAddress"]:
            name = NAMES[len(self.addresses)]
            address = receipt["contractAddress"].lower()
            check(address not in self.addresses and int(receipt["status"], 16) == 1,
                  "unexpected deployment")
            self.addresses[address] = name
            self.coverage.register(name, self.rpc("eth_getCode", address, hex(block)))
            return
        tree = self.rpc("debug_traceTransaction", tx, TREE)
        gas = int(receipt["gasUsed"], 16)
        check(tree["from"] == req["from"] and tree["input"] == req["data"]
              and int(tree["gasUsed"], 16) == gas, "transaction trace differs from receipt")
        failed = int(receipt["status"], 16) == 0
        header = self.rpc("eth_getBlockByNumber", hex(block), False)
        check(header["transactions"] == [tx], "not the only transaction in this block")
        context = {"time": header["timestamp"], "number": hex(block)}
        self.steps(req, hex(block - 1), tree, failed, tree.get("output", "0x"), gas, context)
        self.coverage.transactions += 1
        self.coverage.reverted += int(failed)

    def steps(self, req, block, tree, failed, output, gas=None, context=None):
        check(tree["to"] == req["to"] and bool(tree.get("error")) == failed, "call trace target or status")
        options = dict(STEPS, blockOverrides=context) if context else STEPS
        steps = self.rpc("debug_traceCall", req, block, options)
        check(steps["failed"] == failed and steps["returnValue"] == output, "step replay outcome")
        check(gas is None or steps["gas"] == gas, "step replay gas")
        self.coverage.record(self.addresses, tree, steps["structLogs"])


def keccak_abi(rpc, address):
    """Check public format constants and both sides of the exact-length guard."""
    def read(signature, args=b""):
        req = {"to": address, "data": "0x" + (selector(signature) + args).hex()}
        return rpc("eth_call", req, "latest")

    for name, value in (("GKR_SCALARS()", 876), ("GKR_BYTES()", 14016)):
        check(read(name) == "0x" + word(value).hex(), name)
    for length in (14015, 14017):
        args = encode(["bytes32", "bytes"], [bytes(32), bytes(length)])
        expect_error(lambda: read("verifyGkr(bytes32,bytes)", args), "InvalidProof")


def collect(profile, spec, code, *, extras=(), campaign_seed=None):
    check(set(code) == set(NAMES) and all(digest(code[n]) == spec["creation"][n] for n in NAMES),
          "expected pinned creation bytecode")
    coverage = Coverage()
    for index, route in enumerate(spec["tests"]):
        with local() as rpc:
            observed = Observed(rpc, coverage)
            replay(observed, profile, spec, code, route)
            if index == 0:
                keccak_abi(observed, next(a for a, n in observed.addresses.items() if n == MODULES[0]))
        if campaign_seed is not None:
            with local(timestamp=START) as rpc:
                campaign(Observed(rpc, coverage), profile, spec, code, route, campaign_seed)
    for extra in extras:
        with local() as rpc:
            extra(Observed(rpc, coverage), profile, spec, code)
    return coverage.report(profile)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("choice", "cached"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = collect(args.profile, *build(args.profile))
    args.output.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
