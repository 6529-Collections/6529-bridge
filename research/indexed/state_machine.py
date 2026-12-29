"""Seeded relay, failover and publication checks on the local Keccak verifier."""
import argparse
from collections import Counter
from dataclasses import dataclass, field
from random import Random
import time

from eth_abi import decode, encode
from eth_hash.auto import keccak

from .compile_lab import HERE, build, check, verified
from .replay import install, local, selector

ZERO = bytes(32)
START = 1792454400
SLOT = 300
PREPARED = keccak(b"Prepared(bytes32,bytes32,address)")
FINALIZED = keccak(b"Finalized(bytes32,bytes32,bytes32,uint64,bytes32,bytes32,address)")


def word(n):
    return n.to_bytes(32, "big")


def raw(h):
    return bytes.fromhex(h.removeprefix("0x"))


def split_words(buf):
    return [buf[i:i + 32] for i in range(0, len(buf), 32)]


@dataclass(frozen=True)
class Step:
    height: int
    first: bytes
    last: bytes
    claim: bytes
    state: bytes
    root: bytes
    native_ms: int

    @classmethod
    def load(cls, step, latest):
        """Rebuild a typed claim from the pinned wire, independently of gate reads."""
        first, last = (verified(HERE / "fixtures" / (h + ".abi"), h) for h in step["inputs"])
        check(last[:4] == selector("confirm(bytes,bytes)"), "wrong second call")
        report, proof = decode(["bytes", "bytes"], last[4:])
        check(len(report) == 584 and proof, "missing proof or report")
        packed = split_words(report[:512])
        amounts = [report[i:i + 8].rjust(32, b"\0") for i in range(512, 544, 8)]
        terminal = split_words(raw(latest))
        # FinalizedState has twelve words. Both states use the same network,
        # clock, schedule and roster. Only the first has a verifier version.
        states = []
        for k in range(2):
            base = 544 + 16 * k
            height = int.from_bytes(report[base:base + 8], "big")
            native_ms = int.from_bytes(report[base + 8:base + 16], "big")
            rule = int.from_bytes(report[576 + 4 * k:580 + 4 * k], "big")
            check(native_ms == (START + height * SLOT) * 1000, "wrong native clock")
            block, state = packed[8 + 4 * k:10 + 4 * k]
            states.append(b"".join([terminal[0], block, state, word(height // 8), word(height),
                                    word(height), word(native_ms), word(rule), terminal[8], packed[10],
                                    packed[14] if k else packed[11], ZERO if k else terminal[11]]))
        # Claim header, one statement, three boundaries, two early and two
        # late weights, two populated states, one empty state and manifest.
        claim = b"".join([*packed[:5], ZERO, ZERO, *packed[5:8], ZERO, *amounts[:2],
                          ZERO, ZERO, *amounts[2:], ZERO, ZERO, *states, bytes(12 * 32), packed[15]])
        height = step["height"]
        check(len(claim) == 56 * 32 and states[0][160:192] == word(height), "height mismatch")
        check(states[0][32:64] == raw(step["root"]), "block mismatch")
        return cls(height, first, last, claim, states[0], raw(step["root"]), (START + height * SLOT) * 1000)


@dataclass
class Model:
    domain: bytes
    published: dict
    pending: dict = field(default_factory=dict)
    accepted: bytes = ZERO
    table: bytes = ZERO
    weights: bytes = ZERO
    state: bytes = b""
    depth: int = 0

    def identifier(self, step):
        return keccak(self.domain + self.accepted + step.claim)


def expect_error(fn, expected):
    """Require a contract error, never a transport failure or an empty revert."""
    try:
        fn()
    except ValueError as exc:
        error = exc.args[0]
        if not isinstance(error, dict) or error.get("code") != 3:
            raise
        got = error.get("data")
        check(got == "0x" + selector(expected + "()").hex(), ("wrong error", expected, got))
    else:
        raise AssertionError("expected " + expected)


def check_state(read, model):
    """Compare the whole visible head, candidate IDs and the full fixture root set."""
    check(read("domain()") == model.domain, "domain changed")
    check(read("accepted()") == model.accepted, "accepted claim differs")
    check(read("depth()") == word(model.depth), "depth differs")
    check(read("table()") == model.table, "seat table changed")
    check(read("weightHash()") == model.weights, "weights changed")
    if model.state:
        check(read("latest()") == model.state, "latest state differs")
    else:
        expect_error(lambda: read("latest()"), "InvalidProof")
    for root, at in model.published.items():
        check(read("published(bytes32)", root) == word(at), ("publication time", root.hex()))
    for identifier, pending in model.pending.items():
        check(read("pending(bytes32)", identifier) == word(int(pending)), ("pending", identifier.hex()))


def event(receipt, gate, topics, data):
    emitted = [item for item in receipt["logs"] if item["address"].lower() == gate.lower()]
    check(len(emitted) == 1, "expected one gate event")
    check(list(map(raw, emitted[0]["topics"])) == topics, "event signature or indexed fields")
    check(raw(emitted[0]["data"]) == data, "event fields")


def campaign(rpc, profile, spec, code, route, seed):
    """One reproducible progression. The seed changes actors and action order."""
    rng = Random(seed)
    tally = Counter()
    users = rpc("eth_accounts")
    check(len(users) == 3, "actor count")

    def transact(data, sender, to=None, *, success=True):
        check(len(data) <= 125000, "input cap")
        tx = {"from": users[sender], "data": "0x" + data.hex(), "gas": hex(16_000_000)}
        if to:
            tx["to"] = to
        txid = rpc("eth_sendTransaction", tx)
        deadline = time.monotonic() + 15
        while (receipt := rpc("eth_getTransactionReceipt", txid)) is None:
            check(time.monotonic() < deadline, "no receipt")
            time.sleep(0.02)
        check(receipt["transactionHash"] == txid and receipt["from"] == users[sender], "wrong receipt")
        check(int(receipt["status"], 16) == success, (txid, "expected success", success))
        check(int(receipt["gasUsed"], 16) < 16_000_000, "gas exhausted")
        return receipt

    def deploy(data, sender, to=None):
        receipt = transact(data, sender, to)
        return receipt["contractAddress"], int(receipt["gasUsed"], 16)

    routes = {name: [Step.load(s, t["latest"]) for s in t["steps"]] for name, t in spec["tests"].items()}
    test = spec["tests"][route]
    addresses, setup = install(profile, spec, code, deploy)
    check(setup == test["setup"], "different installation")
    gate = addresses["Burst"]

    def read(signature, arg=b""):
        data = selector(signature) + arg
        return raw(rpc("eth_call", {"to": gate, "data": "0x" + data.hex()}, "latest"))

    model = Model(read("domain()"), {step.root: 0 for steps in routes.values() for step in steps})
    recorded = set()
    check(model.domain != ZERO, "empty domain")
    check_state(read, model)

    def reject(label, data, reason=None):
        sender = rng.randrange(3)
        if reason:
            tx = {"to": gate, "from": users[sender], "data": "0x" + data.hex()}
            expect_error(lambda: rpc("eth_call", tx, "latest"), reason)
        receipt = transact(data, sender, gate, success=False)
        check(not receipt["logs"], "failed action emitted events")
        check_state(read, model)
        tally[label] += 1
        return receipt

    def prepare(step, sender):
        identifier = model.identifier(step)
        data = step.first
        if step.height in recorded:
            # A losing request for this height already installed its proof
            # frame. Keep the new parent and native evidence. Omit just the
            # reusable frame and its inclusion proof on this second request.
            reject("recorded frame", data, "AlreadyRecorded")
            types = ["bytes", "(bytes32,bytes32,bytes32,bytes32)", "bytes", "bytes",
                     "bytes32", "bytes", "bytes"]
            check(data[:4] == selector("advance(" + ",".join(types) + ")"), "expected continuation")
            args = decode(types, data[4:])
            check(args[-2] and args[-1], "missing opening")
            data = data[:4] + encode(types, [*args[:-2], b"", b""])
        receipt = transact(data, sender, gate)
        recorded.add(step.height)
        event(receipt, gate, [PREPARED, identifier, step.claim[:32], raw(users[sender]).rjust(32, b"\0")], b"")
        model.pending[identifier] = True
        check_state(read, model)
        tally["prepare"] += 1

    def finalize(step, sender, due):
        identifier = model.identifier(step)
        check(model.pending[identifier] and not model.published[step.root], "model transition")
        rpc("evm_setNextBlockTimestamp", due)
        receipt = transact(step.last, sender, gate)
        block = rpc("eth_getBlockByNumber", receipt["blockNumber"], False)
        check(int(block["timestamp"], 16) == due, "clock boundary")
        table, weights = step.claim[32:64], step.claim[64:96]
        check(not model.depth or (table, weights) == (model.table, model.weights), "changed authority")
        event(receipt, gate, [FINALIZED, identifier, step.root, step.state[64:96]],
              encode(["uint64", "bytes32", "bytes32", "address"], [step.height, table, weights, users[sender]]))
        model.pending[identifier] = False
        model.accepted = identifier
        model.table, model.weights = table, weights
        model.state = step.state
        model.depth += 1
        model.published[step.root] = step.native_ms
        check_state(read, model)
        tally["confirm"] += 1

    for i, step in enumerate(routes[route]):
        a, b, c = rng.sample(range(3), 3)
        identifier = model.identifier(step)
        model.pending[identifier] = False
        reject("unprepared", step.last, "Mismatch")
        # A second valid request can race the first at the same parent.
        # Each has its own pending ID. Only one can become the next head.
        alternatives = [s[i] for s in routes.values() if len(s) > i and s[:i] == routes[route][:i]
                        and s[i].height != step.height]
        rival = rng.choice(alternatives) if alternatives else None
        candidates = [(step, a)]
        if rival:
            candidates.append((rival, c))
            rng.shuffle(candidates)
        for candidate, actor in candidates:
            prepare(candidate, actor)
        report, proof = decode(["bytes", "bytes"], step.last[4:])
        changed = bytearray(report)
        changed[rng.randrange(len(report))] ^= 1 << rng.randrange(8)
        altered = step.last[:4] + encode(["bytes", "bytes"], [bytes(changed), proof])
        empty = step.last[:4] + encode(["bytes", "bytes"], [report, b""])
        actions = [("changed report", altered, "Mismatch"), ("empty proof", empty, "Mismatch"),
                   ("already prepared", step.first, "Duplicate")]
        if i:
            actions.append(("stale", routes[route][i-1].last, "Mismatch"))
        rng.shuffle(actions)
        for action in actions:
            reject(*action)
        due = step.native_ms // 1000 + 24 * SLOT
        rpc("evm_setNextBlockTimestamp", due - 2)
        rpc("evm_mine")
        rpc("evm_setNextBlockTimestamp", due - 1)
        early = reject("early", step.last, "Early")
        block = rpc("eth_getBlockByNumber", early["blockNumber"], False)
        check(int(block["timestamp"], 16) == due - 1, "early clock")
        # Only a complete proof can finish. A failed attempt at the deadline
        # leaves the exact same pending ID usable by an unrelated sender.
        snap = rpc("evm_snapshot")
        rpc("evm_setNextBlockTimestamp", due)
        bad = bytearray(step.last)
        bad[len(bad) // 2] ^= 1
        reject("changed proof", bytes(bad))
        # A valid confirmation followed by an application request at a
        # different root must roll the whole transaction back, including logs.
        wrong_root = selector("confirmAndOpen(bytes,bytes,bytes32,bytes,bytes,uint64)") + encode(
            ["bytes", "bytes", "bytes32", "bytes", "bytes", "uint64"], [report, proof, ZERO, b"", b"", 0])
        reject("atomic rollback", wrong_root, "InvalidProof")
        # Replay the same boundary second with a good proof on a fresh branch.
        check(rpc("evm_revert", snap), "snapshot restore")
        check_state(read, model)
        finalize(step, b, due)
        reason = "Duplicate" if step.height == 304 else "Mismatch"
        reject("replayed", step.last, reason)
        if rival:
            reject("lost race", rival.last, reason)
    check(model.state == raw(test["latest"]), "pinned endpoint")
    return tally


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("choice", "cached"))
    parser.add_argument("--seed", type=lambda n: int(n, 0), default=0x6529)
    parser.add_argument("--runs", type=int, default=2)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("positive --runs required")
    spec, code = build(args.profile, current=True)
    expected = {"two": [296, 304]}
    if args.profile == "choice":
        expected.update(both=[288, 296, 304], jump=[288, 304])
    check({name: [s["height"] for s in test["steps"]] for name, test in spec["tests"].items()}
          == expected, "missing or unexpected campaign route")
    total = Counter()
    for offset in range(args.runs):
        seed = args.seed + offset
        for route in spec["tests"]:
            print(args.profile, route, "seed", hex(seed), flush=True)
            with local(timestamp=START) as rpc:
                total.update(campaign(rpc, args.profile, spec, code, route, seed))
    publications = args.runs * sum(map(len, expected.values()))
    for label in ("unprepared", "early", "atomic rollback", "changed proof", "confirm", "replayed"):
        check(total[label] == publications, ("missing transition", label))
    if args.profile == "choice":
        check(total["lost race"] == 5 * args.runs and total["recorded frame"] == 3 * args.runs,
              "incomplete race coverage")
    print("checked", total.total(), "actions", dict(total))


if __name__ == "__main__":
    main()
