"""Offline reproduction. Run from the project root with python -B -m tools.r19.reproduce."""

import argparse
import json
from pathlib import Path
import re
import subprocess

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, list_root, tagged, word
from reader.execution import ADAPTER, Rehearsal, TOKEN_HASH, ZERO
from .reproduce_recovery import recover


def forge(contract, test, verbosity="-vvvv"):
    check(all(re.fullmatch(r"\w+", name) for name in (contract, test)), "expected Contract.testMethod")
    cmd = ["forge", "test", "--offline", "-j", "2", "--fuzz-seed", "0x6529",
           "--match-contract", f"^{contract}$", "--match-test", rf"^{test}\(\)$",
           verbosity, "--json"]
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=300)
    suites = json.loads(proc.stdout)
    check(len(suites) == 1, "missing or ambiguous suite")
    tests = next(iter(suites.values()))["test_results"]
    check(list(tests) == [test + "()"], "missing or ambiguous test")
    result = tests[test + "()"]
    check(proc.returncode == 0 and result["status"] == "Success", f"{test}: {result['reason']}")
    return result


def slot_delta(arena, node):
    """Net change in nonzero storage words, omitting reverted subtrees."""
    if not node["trace"]["success"]:
        return 0
    change = 0
    for step in node["trace"]["steps"]:
        op = step["storage_change"]
        if op and op["reason"] == "SSTORE":
            change += bool(int(op["value"], 16)) - bool(int(op["had_value"], 16))
    return change + sum(slot_delta(arena, arena[i]) for i in node["children"])


def calls(result, phase="Execution"):
    # Keep the outer application call once. Its gas already includes subcalls.
    cheat = "0x7109709ecfa91a80626ff3989d68f67f5b1dd12d"
    arena = dict(result["traces"])[phase]["arena"]
    rows = []
    for node in arena:
        call = node["trace"]
        if node["parent"] == 0 and call["kind"] == "CALL" and call["address"] != cheat:
            change = slot_delta(arena, node) if call["steps"] else None
            rows.append((dict(call, net_slots=change), node["logs"]))
    return rows


def estimate(calldata, execution):
    # Model each successful non-creation call as a Prague transaction, no access list.
    tokens = len(calldata) + 3 * (len(calldata) - calldata.count(0))
    return 21_000 + max(4 * tokens + execution, 10 * tokens)


def costs(rows):
    records = []
    for call, _ in rows:
        data = bytes.fromhex(call["data"][2:])
        gas = call["gas_used"]
        records.append({"selector": call["data"][:10], "to": call["address"],
                        "bytes": len(data), "execution_gas": gas, "success": call["success"],
                        "estimated_gas": estimate(data, gas), "net_slots": call.get("net_slots")})
    return {"calls": records, **totals(records)}


def totals(records):
    passed = [record for record in records if record["success"]]
    check(passed, "no successful direct calls")
    total = sum(record["estimated_gas"] for record in passed)
    return {"successful_calls": len(passed),
            "success_bytes": sum(record["bytes"] for record in passed),
            "success_estimated_gas": total,
            "fee_wei_by_gwei": {str(p): total * p * 10**9 for p in (1, 10, 100)}}


def trace(rows, setup=()):
    """Group receiver work by actual acceptances, including a stalled interval."""
    report = costs(rows)
    replayed = "0x" + keccak(b"Replayed(uint64,bytes32)").hex()
    opened = "0x" + keccak(b"OpenedRoster(uint32,bytes32)").hex()
    accepted = "0x" + keccak(b"AcceptedFixture(uint64,bytes32,uint64)").hex()

    def receiver_events(address, logs):
        topics = [log["raw_log"]["topics"] for log in logs
                  if log["address"] == address and log["raw_log"]["topics"]]
        return topics if any(t[0] in (replayed, opened) for t in topics) else []

    setup_relay = [(call, logs) for call, logs in setup
                   if call["success"] and receiver_events(call["address"], logs)]
    if setup_relay:
        report["setup_relay"] = costs(setup_relay)
    intervals = []
    pending = []
    replay = []
    other = []
    receiver = None
    for record, (_, logs) in zip(report["calls"], rows, strict=True):
        if not record["success"]:
            continue
        events = receiver_events(record["to"], logs)
        if not events:
            other.append(record)
            continue
        check(receiver is None or receiver == record["to"], "multiple replay receivers")
        receiver = record["to"]
        replay.append(record)
        pending.append(record)
        for topics in events:
            if topics[0] == accepted:
                intervals.append({"epoch": int(topics[1], 16), "root": topics[2],
                                  "calls": len(pending), "bytes": sum(r["bytes"] for r in pending),
                                  "estimated_gas": sum(r["estimated_gas"] for r in pending)})
                pending = []
    if receiver:
        initial = report.get("setup_relay", {}).get("calls", [])
        check(all(row["to"] == receiver for row in initial), "different setup receiver")
        report["receiver_including_setup"] = totals(initial + replay)
        if other:
            report["other_calls"] = totals(other)
        report["combined_including_setup"] = totals(initial + report["calls"])
        report["checkpoint_intervals"] = intervals
        report["remaining_relay_gas"] = sum(r["estimated_gas"] for r in pending)
    return report


def executed(message, effect):
    # Reconstruct the receipt from the independent reader's native authorization
    # and intended call. The token is the target of the second call.
    topics = [keccak(b"Executed(uint64,bytes32,bytes32,address,uint256)"),
              word(message.nonce), message.id, message.leaf]
    return {"topics": ["0x" + value.hex() for value in topics],
            "data": "0x" + (message.payload[:32] + word(effect.wei)).hex()}


def legacy():
    replay = Path("replay/replay.json").read_bytes()
    reference = Rehearsal(replay)
    history = reference.history
    for i, expected in enumerate(history.registries, 1):
        check(Path(f"replay/registry-{i}.bin").read_bytes() == expected, "registry mismatch")
    rows = calls(forge("NativeReplayTest", "testRealReplayMovesEtherAndToken"))
    check(len(rows) == 11 and len(history.messages) == 2, "unexpected replay length")
    root = list_root("6529.OutboxRoot.v2", [msg.leaf for msg in history.messages])
    for i, (call, logs) in enumerate(rows[:8], 1):
        check(call["success"] and call["gas_used"] < 14_500_000 and len(logs) == 1, "advance")
        log = logs[0]["raw_log"]
        sig = keccak(b"Advanced(uint64,bytes32,bytes32,bytes32,uint64,uint64)")
        check(log["topics"][:2] == ["0x" + sig.hex(), "0x" + word(i).hex()], "advance order")
        signed, total, _ = history.weights[i - 1]
        check(bytes.fromhex(log["data"][2:]) == root + word(signed) + word(total), "root or weight")
    check(log["topics"][2] == "0x" + history.tip.hex(), "divergent terminal tip")
    check(not rows[9][0]["success"] and not rows[9][1], "expected failed duplicate")
    for i, (code, result) in enumerate(((ZERO, b""), (TOKEN_HASH, word(1))), 1):
        call, logs = rows[8 if i == 1 else 10]
        effect = reference.deliver(i, history.timestamp, code, result)
        check(call["success"] and call["address"] == "0x" + ADAPTER.hex() and len(logs) == 1
              and logs[0]["address"] == call["address"]
              and logs[0]["raw_log"] == executed(history.messages[i - 1], effect), "receipt mismatch")
    check(reference.remaining == (0, 0), "payment totals")
    return {"tip": "0x" + history.tip.hex(), "replay_bytes": len(replay),
            "checkpoint_words": len(history.registries) * 3, "spent_ids": len(history.messages),
            "recurring": costs(rows[:8]), "delivery": costs(rows[8:])}


def claims():
    # The anchor is supplied by the test. Rebuild the calldata from the
    # validator fixture and the expected log from the campaign inputs.
    initial = json.loads(Path("fixtures/r19/identity/vectors.json").read_bytes())["initial"]
    root = bytes.fromhex(initial["blockRoot"][2:])
    principal = bytes([0xaa]) * 32
    check(initial["height"] == 4 and initial["ruleVersion"] == 19
          and initial["principalA"]["answer"]["status"] == 1
          and int(initial["nicA"]["answer"]["sum"]) == 100, "campaign inputs")
    rows = calls(forge("EligibilityTest", "testOneClaimPerPrincipal", "-vvvvv"))
    selector = keccak(b"claim(bytes32,uint64,(bytes,bytes,bytes))")[:4]
    attempts = [(call, logs) for call, logs in rows if call["data"].startswith("0x" + selector.hex())]
    check(len(attempts) == 3 and attempts[0][0]["address"] == attempts[1][0]["address"]
          != attempts[2][0]["address"], "campaign count or addresses")
    for (call, logs), wallet, action in zip(attempts, "ABB", (b"admission", None, b"attendance")):
        keys = ("binding" + wallet, "principalA", "nicA")
        check(initial[keys[0]]["answer"]["principalId"] == "0x" + principal.hex(), "principal")
        proofs = [bytes.fromhex(initial[name]["stateProof"][2:]) for name in keys]
        data = selector + encode(["bytes32", "uint64", "(bytes,bytes,bytes)"], [root, 4, proofs])
        check(call["data"] == "0x" + data.hex(), "claim calldata")
        if action is None:
            check(not call["success"] and not logs, "unexpected second award")
            continue
        address = bytes([0x11 if wallet == "A" else 0x22]) * 20
        topics = [keccak(b"Claimed(bytes32,bytes32,address,bytes32,uint64,uint64)"),
                  action.ljust(32, b"\0"), principal, address.rjust(32, b"\0")]
        body = root + word(4) + word(initial["nativeTime"] // 1000)
        event = {"topics": ["0x" + item.hex() for item in topics], "data": "0x" + body.hex()}
        check(call["success"] and len(logs) == 1 and logs[0]["address"] == call["address"]
              and logs[0]["raw_log"] == event, "claim receipt")
    return {"fixed_root": initial["blockRoot"], "admission": costs(attempts[:2]),
            "other_action": costs(attempts[2:])}


def roster():
    # Size a weighted, all-active synthetic roster. No key admission, quorum
    # certificate or chain history is inferred from these measurements.
    from ethproof.beacon import G1
    from itertools import accumulate
    from time import perf_counter_ns

    size = 13_796
    sample = json.loads(Path("replay/replay.json").read_bytes())["epochs"][0]["roster"]
    weights = [int(row["weight"]) for row in sample]
    check(len(weights) == 12 and sum(weights) == 749, "unexpected weight fixture")
    start = perf_counter_ns()
    rows = []
    for i in range(size):
        key = G1.scalar_mul(i + 1).compress()
        kid = tagged("6529.KeyId.v1", word(4), keccak(key))
        rows.append((kid, key, word(i + 1), weights[i % 12]))
    rows.sort()
    check(len({item[0] for item in rows}) == size, "repeated key")
    packed = b"".join(kid + key + acc + w.to_bytes(8, "big") + b"\x00\x01" for kid, key, acc, w in rows)
    level = [(tagged("6529.ChainRosterLeaf.v1", kid, acc, word(w), ZERO, word(1)), w)
             for kid, _, acc, w in rows]
    while len(level) > 1:
        level = [(tagged("6529.MerkleSumNode.v1", a, word(x), b, word(y)), x + y)
                 for (a, x), (b, y) in zip(level[::2], level[1::2])] + (level[-1:] if len(level) % 2 else [])
    top, total = level[0]
    root = tagged("6529.ChainRosterRoot.v1", word(20769), word(size), top, word(total), word(total), ZERO)
    prefix = next(i for i, weight in enumerate(accumulate(r[-1] for r in rows), 1)
                  if weight * 3 > total * 2)
    return {"keys": size, "weight": total, "first_quorum_prefix": prefix, "root": "0x" + root.hex(),
            "packed_bytes": len(packed), "build_ns": perf_counter_ns() - start}


def lag(history):
    """Measure an already checked export. This does not authenticate consensus."""
    rules = history["rules"]
    blocks = history["blocks"]
    check(len(blocks) == history["blockCount"] and rules["testClockOnly"] is True, "fixture shape")
    slots = {}
    peak = 0
    final = None
    advances = []
    paid = []
    previous = 0
    for block in blocks:
        slot, root = block["slot"], block["root"]
        txs = block.get("txs", [])
        check(block.get("txCount", 0) == len(txs), "transaction count")
        if txs:
            paid.append({"slot": slot, "transactions": len(txs),
                         "encoded_bytes": sum(len(bytes.fromhex(t["encoded"][2:])) for t in txs),
                         "ru_used": sum(int(t["ruUsed"]) for t in txs),
                         "native_fee": str(sum(int(t["feePaid"]) for t in txs))})
        check(root not in slots and slot > previous, "repeated root or invalid slot")
        slots[root] = previous = slot
        epoch = block["finalizedEpoch"]
        if epoch == 0 and final is None:
            continue
        new = block["finalizedRoot"]
        check(new in slots and slots[new] == rules["slotsPerEpoch"] * epoch < slot,
              "unavailable or mismatched finalized block")
        if final != new:
            check(final is None or slots[new] > slots[final], "finality regression")
            advances.append([slots[new], slot])
            final = new
        peak = max(peak, slot - slots[new])
    check(advances, "no finality")
    return {"slot_ms": rules["slotMs"], "finalized_slot_and_first_head": advances,
            "peak_lag_slots_after_first_progress": peak, "transactions_by_slot": paid}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--claims", action="store_true", help="check only the fixed-root claim receipts")
    mode.add_argument("--history", type=Path, help="summarize delay and transaction fees in a local FFG fixture")
    mode.add_argument("--trace", metavar="Contract.testMethod", action="append",
                        help="only measure the named offline Forge fixture(s)")
    parser.add_argument("--storage", action="store_true", help="record opcodes on small --trace runs")
    args = parser.parse_args()
    if args.storage and not args.trace:
        parser.error("--storage requires --trace")
    if args.claims:
        report = claims()
    elif args.history:
        report = lag(json.loads(args.history.read_bytes()))
    elif args.trace:
        level = "-vvvvv" if args.storage else "-vvvv"
        report = {}
        for name in args.trace:
            if name.count(".") != 1:
                parser.error("expected Contract.testMethod")
            result = forge(*name.split("."), verbosity=level)
            setup = calls(result, "Setup") if "Setup" in dict(result["traces"]) else []
            report[name] = trace(calls(result), setup)
    else:
        scale = forge("ScaleTest", "test392IndependentKeys", verbosity="-vv")
        report = {"synthetic_recovery": recover(), "legacy": legacy(),
                  "signature_only": scale["decoded_logs"], "synthetic_roster": roster()}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
