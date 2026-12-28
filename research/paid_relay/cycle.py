"""Run two native payment policies against the same local, unmodified Keccak gate."""
import argparse
from contextlib import redirect_stdout
import json
import sys

from eth_abi import encode
from eth_hash.auto import keccak
import rlp
from trie import HexaryTrie

from research.indexed.compile_lab import ROOT, build, check, compile_units
from research.indexed.replay import install, local, selector
from research.indexed.state_machine import FINALIZED, Step, event, raw, word
from .budget import GAS
from .emissions import UNIT
from .native_market import DAY, PERIOD, Ledger, Target, Fact
from .trial import Trial

TOPIC = keccak(b"Delivered(bytes32,bytes32,address,uint64)")


def publication_code():
    name = "research/paid_relay/Publication.sol"
    sources = (name,)
    return compile_units("0.8.37", {s: (ROOT / s).read_bytes() for s in sources},
                         {"Publication": name})["Publication"]


def verify_storage(rpc, endpoint, codehash, statement, expected):
    """Check account and storage witnesses under an assumed local header."""
    header = rpc("eth_getBlockByNumber", "latest", False)
    key = keccak(statement + word(0))
    data = rpc("eth_getProof", endpoint, ["0x" + key.hex()], header["number"])

    def verify(root, path, nodes):
        return HexaryTrie.get_from_proof(root, keccak(path), [rlp.decode(raw(n)) for n in nodes])

    account = verify(raw(header["stateRoot"]), raw(endpoint), data["accountProof"])
    _, _, root, runtime = rlp.decode(account)
    check(runtime == codehash and root == raw(data["storageHash"]), "code or storage root")
    value = verify(root, key, data["storageProof"][0]["proof"])
    check(value == (rlp.encode(expected.lstrip(b"\0")) if expected else b""), "delivery slot")
    return int(header["timestamp"], 16)


def verify_receipt(rpc, receipt, endpoint, target, output, sender, *, combined_step=None):
    """Recompute the exact one-transaction receipt trie and the delivery log."""
    header = rpc("eth_getBlockByNumber", receipt["blockNumber"], False)
    check(header["transactions"] == [receipt["transactionHash"]] and header["hash"] == receipt["blockHash"]
          and receipt["to"] == endpoint and receipt["from"] == sender and int(receipt["type"], 16) == 2
          and int(receipt["status"], 16) == 1, "receipt context")
    logs = [[raw(e["address"]), list(map(raw, e["topics"])), raw(e["data"])] for e in receipt["logs"]]
    trie = HexaryTrie({})
    trie[rlp.encode(0)] = b"\x02" + rlp.encode([1, int(receipt["cumulativeGasUsed"], 16),
                                            raw(receipt["logsBloom"]), logs])
    check(trie.root_hash == raw(header["receiptsRoot"]), "receipt inclusion")
    t = int(header["timestamp"], 16)
    if combined_step is not None:
        step = combined_step
        check(len(logs) == 2, "expected publication and delivery")
        event(dict(logs=receipt["logs"][:1]), endpoint, [FINALIZED, target.statement, step.root, step.state[64:96]],
              encode(["uint64", "bytes32", "bytes32", "address"],
                     [step.height, step.claim[32:64], step.claim[64:96], sender]))
        receipt = dict(logs=receipt["logs"][1:])
    event(receipt, endpoint, [TOPIC, target.statement, output, encode(["address"], [sender])], word(t))
    return Fact(target.route, target.statement, t, output, raw(sender), t)


def sample(target, scheduled, now, deadline):
    """One synthetic currency. The previous issuance day has already settled."""
    ledger = Ledger(target.route, {"alice": 300 * UNIT, "bob": 200 * UNIT, "carol": 500 * UNIT},
                    start=now // DAY * DAY - DAY)
    ledger.at(now).settle_day(0)
    if not scheduled:
        for i, (owner, balance) in enumerate(ledger.balances.items()):
            body = ((target.height - i).to_bytes(8, "big") + (deadline * 1000).to_bytes(8, "big")
                    + balance.to_bytes(16, "big"))
            ledger.submit(owner, 0, body)
    ledger.open(target, deadline, now + 60, scheduled=scheduled)
    ledger.bid("other", 230 * UNIT, 200 * UNIT)
    ledger.bid("worker", 200 * UNIT, 180 * UNIT)
    return ledger


def compare(trial, gate, step, parent, statement, *, last=None, capture=None, integrated=False, grid=False):
    rpc = trial.rpc
    confirm = last or step.last
    check(confirm[:4] == selector("confirm(bytes,bytes)"), "confirm shape")
    output = keccak(confirm[4:])
    if integrated:
        endpoint, deployment = gate, 0
        confirm = selector("confirmPaid(bytes,bytes)") + confirm[4:]
    else:
        endpoint, deployment = trial.send(publication_code() + encode(["address"], [gate]), 0)
    runtime = keccak(raw(rpc("eth_getCode", endpoint, "latest")))
    # Route and target are assumed known on the source side in this lab.
    route = keccak(keccak(b"6529.Checkpoint.Rehearsal.v1") + step.state[:32] + word(31337)
                   + raw(gate) + raw(endpoint) + runtime + trial.read(gate, "domain()"))
    target = Target(route, parent, statement, step.height, step.native_ms // 1000)
    boundary = (target.source // PERIOD + 1) * PERIOD
    check(boundary - target.source == 9600, "trial clock")
    scenarios = {}
    modes = ("scheduled", "accelerated", "timeout", "late")
    if grid:
        check(integrated and int(rpc("eth_blockNumber"), 16) == 19, "grid start")
        for _ in range(12):
            rpc("evm_mine")
        modes += ("miss",)
    for mode in modes:
        snap = rpc("evm_snapshot")
        scheduled = mode in ("scheduled", "miss")
        now = boundary if scheduled else target.source + 7200
        deadline = target.source + PERIOD if scheduled else boundary - 1
        ledger = sample(target, scheduled, now, deadline)
        reserve = ledger.reserve + ledger.locked
        # Test clock only. The feasibility model prices latency separately.
        ledger.at(now + 120).commit("worker", output)
        deliver = deadline if mode in ("timeout", "late", "miss") else now + 600
        if mode in ("timeout", "miss"):
            rpc("evm_setNextBlockTimestamp", deliver)
            rpc("evm_mine")
            observed = verify_storage(rpc, endpoint, runtime, statement, b"")
            fact = Fact(route, statement, observed)
            gas = 0
        else:
            rpc("evm_setNextBlockTimestamp", deliver)
            _, gas = trial.send(confirm, 2, endpoint)
            fact = verify_receipt(rpc, trial.receipt, endpoint, target, output, trial.users[2],
                                  combined_step=step if integrated else None)
            check(fact.delivered == deliver and trial.read(gate, "latest()") == step.state
                  and trial.read(gate, "accepted()") == statement, "terminal state")
            stored = keccak(encode(["bytes32", "address", "uint64"], [output, trial.users[2], deliver]))
            check(verify_storage(rpc, endpoint, runtime, statement, stored) == deliver, "storage time")
        if capture is not None:
            capture(mode, rpc, endpoint, runtime, gate, step, target, output, now + 120, deadline,
                    trial.receipt if gas else None, fact)
        if gas:
            trial.send(confirm, 1, endpoint, reject=selector("Duplicate()"))
        # The local header is a fixture. Advance native time to model delayed evidence.
        ledger.at(deadline).park()
        paid = ledger.at(deadline + 3600).reconcile(fact)
        ledger.audit()
        check(paid == (380 * UNIT if deliver < deadline else 0), "fee outcome")
        check(ledger.reserve == reserve - (paid if scheduled else 0) and not ledger.requests, "source separation")
        if paid:
            check(ledger.balances["worker"] == 200 * UNIT
                  and ledger.balances["evm:" + trial.users[2][2:]] == 180 * UNIT, "worker split")
        if not scheduled:
            check([ledger.balances[u] for u in ("alice", "bob", "carol")] ==
                  [n * UNIT - n * paid // 1000 for n in (300, 200, 500)], "user refunds")
        scenarios[mode] = dict(confirmedGas=gas, nativePaid=paid, reserve=ledger.reserve)
        check(rpc("evm_revert", snap), "reset local state")
    return dict(endpointGas=deployment, scenarios=scenarios, statement=statement.hex())


def run(profile, *, capture=None):
    spec, code = build(profile)
    test = spec["tests"]["two"]
    first, step = (Step.load(s, test["latest"]) for s in test["steps"])
    with local(timestamp=step.native_ms // 1000 + 7200 - 100) as rpc:
        trial = Trial(rpc)
        apps, setup = install(profile, spec, code, trial.send)
        gate = apps["Burst"]
        boot = trial.send(first.first, 0, gate)[1] + trial.send(first.last, 1, gate)[1]
        check((setup, boot) == (test["setup"], test["steps"][0]["gas"]), "initial publication")
        parent = trial.read(gate, "accepted()")
        statement = keccak(trial.read(gate, "domain()") + parent + step.claim)
        prep = trial.send(step.first, 1, gate)[1]
        check(trial.read(gate, "pending(bytes32)", statement) == word(1), "wrong preparation")
        result = compare(trial, gate, step, parent, statement, capture=capture)
        total = prep + result["scenarios"]["scheduled"]["confirmedGas"]
        check(total == prep + result["scenarios"]["accelerated"]["confirmedGas"], "different work")
        direct = test["steps"][1]["gas"]
        check(direct < total and total == GAS[profile], "publication cost")
        return dict(profile=profile, gateGas=setup, initialGas=boot, prepGas=prep, paidUpdateGas=total,
                    directGas=direct, **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("choice", "cached"))
    with redirect_stdout(sys.stderr):
        result = run(parser.parse_args().profile)
    print(json.dumps(result, sort_keys=True, indent=2))
