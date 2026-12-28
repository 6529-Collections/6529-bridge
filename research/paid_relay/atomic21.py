"""Verify one continuation from height 296 and check the paid receipt on local Prague."""
from dataclasses import replace
import json
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from research.indexed.compile_lab import build, check, digest, verified
from research.indexed.replay import local, selector
from research.indexed.state_machine import Step, raw, word
from . import carry21, clock20, ordered20, wire19
from .combined import floor
from .cycle import verify_receipt, verify_storage
from .payout_check import GATE
from .trial import ARGS, Trial, fixtures

TAG = bytes.fromhex("52940521")
HERE = Path(__file__).parent
LEVEL = "7236a52bd4f02aa8ff4bd570f14d267222ceb8fe1098bc10d700628067c7d808"


def tree():
    bottom = verified(HERE / "level16.bin", LEVEL)
    data = bytearray(len(bottom)) + bottom
    for i in range(65535, 0, -1):
        data[32*i:32*i+32] = keccak(bytes(data[64*i:64*i+64]))
    check(digest(data[32:]) == clock20.NODES, "different fixed nodes")
    return bytes(data)


def native(packet):
    """Send the new assignment and only the fields required for 321 through 328."""
    original = wire19.expand(packet)[4:]
    check(len(original) == 19200, "reader size")
    sibling = original[4768:4800]
    fields = original[8672:9124] + sibling
    for i in range(8):
        p = 10752 + 1056*i
        check(original[p+896:p+907].hex() == "000000000000000e0006e4", "profile bitmap")
        check(original[p+939:p+971] == sibling, "proof sibling")
        # The reader appends this frame to the history frontier itself.
        fields += (original[p+160:p+224] + original[p+574:p+672] + original[p+768:p+864]
                   + original[p+907:p+939] + original[p+971:p+1035])
    check(len(fields) == 3316, "reader payload")
    return fields


def encode_call(trial, gate, step, proof, nodes, depth):
    a, b = clock20.pack_calls(trial, gate, step, proof, nodes, clock20.IV, 32, 36928,
                              step.first, step.last, table_depth=depth)
    size = 32 << depth
    check(clock20.restore(a, b, nodes[size:2*size]) == proof, "lossy path")
    args = decode(ARGS, a[4:])
    _, short = decode(["bytes", "bytes"], b[4:])
    combined = short[:36928] + args[-1] + short[36928:]
    payload = TAG + native(args[3]) + combined
    return payload, dict(rawBytes=len(proof), proofSha256=digest(proof), inlineBytes=len(combined),
                         pathBytes=len(args[-1]), callBytes=len(payload), floor=floor(payload),
                         callSha256=digest(payload))


def refused(rpc, gate, packet):
    try:
        rpc("eth_call", {"to": gate, "data": "0x" + packet.hex(), "gas": hex(16_000_000)}, "latest")
    except ValueError as error:
        detail = error.args[0]
        check(isinstance(detail, dict) and "revert" in detail.get("message", "").lower(), "unrelated error")
        return
    raise ValueError("accepted different evidence")


def controls(rpc, gate, packet):
    # Run at eligible time on the successful call's exact parent.
    response = rpc("eth_call", {"to": gate, "data": "0x" + packet.hex(), "gas": hex(16_000_000)}, "latest")
    check(response == "0x", "positive simulation")
    offsets = [0, 4, 4+352, 4+451, 456, 3320, 3320+36928, 3320+36932, len(packet)-1]
    for i in range(8):
        # State, signer, reveal, proposal, sidecar, sparse path.
        offsets.extend(488+i*354+j for j in (0, 66, 98, 130, 162, 353))
    for pos in offsets:
        changed = bytearray(packet)
        changed[pos] ^= 1
        refused(rpc, gate, changed)
    refused(rpc, gate, packet[:-1])
    refused(rpc, gate, packet+b"\0")
    return len(offsets) + 2


def update(trial, gate, runtime, target, step, packet):
    rpc = trial.rpc
    rpc("evm_setNextBlockTimestamp", target.source+12600)
    rpc("evm_mine")
    negatives = controls(rpc, gate, packet)
    rpc("evm_setNextBlockTimestamp", target.source+12900)
    gas = trial.send(packet, 2, gate)[1]
    output = keccak(packet)
    receipt = trial.receipt
    check(trial.read(gate, "latest()") == step.state and trial.read(gate, "accepted()") == target.statement,
          "different finalized result")
    fact = verify_receipt(rpc, receipt, gate, target, output, trial.users[2], combined_step=step)
    expected = keccak(output + word(int(trial.users[2], 16)) + word(fact.delivered))
    check(verify_storage(rpc, gate, runtime, target.statement, expected) == target.source+12900,
          "delivery time")
    repeated = trial.send(packet, 1, gate, reject=selector("Duplicate()"))[1]
    check(trial.read(gate, "delivered(bytes32)", target.statement) == expected, "duplicate delivery")
    return dict(paidGas=gas, output=output.hex(), duplicateGas=repeated, refusals=negatives+1)


def replay(spec, original, nodes, proofs, depth):
    code, h = ordered20.build_gate(spec, original, depth, adapt=carry21.adapt)
    test = spec["tests"]["two"]
    first, step = [Step.load(s, test["latest"]) for s in test["steps"]]
    with local(timestamp=clock20.SOURCE+7100) as rpc:
        trial = Trial(rpc)
        addresses, setup, pages = ordered20.install(trial, code, nodes, depth, h)
        gate = addresses["Burst"]
        runtime = keccak(raw(rpc("eth_getCode", gate, "latest")))
        boot = trial.send(first.first, 0, gate)[1] + trial.send(first.last, 1, gate)[1]
        domain = trial.read(gate, "domain()")
        parent = keccak(domain + word(0) + first.claim)
        statement = keccak(domain + parent + step.claim)
        check(trial.read(gate, "accepted()") == parent and gate == GATE, "bootstrap")
        route = keccak(keccak(b"6529.Checkpoint.Rehearsal.v1") + first.state[:32] + word(31337)
                       + raw(gate)*2 + runtime + domain)
        target = replace(clock20.TARGET, route=route, parent=parent, statement=statement)
        result = dict(depth=depth, setupGas=setup, fixedPageGas=pages, initialGas=boot,
                      runtime=runtime.hex(), route=route.hex(), parent=parent.hex(), statement=statement.hex(),
                      publishedRoot=step.root.hex(), runs={})
        for label, proof in proofs.items():
            snap = rpc("evm_snapshot")
            packet, data = encode_call(trial, gate, step, proof, nodes, depth)
            if len(packet) <= 125000:
                data.update(update(trial, gate, runtime, target, step, packet))
                check(data["paidGas"] >= data["floor"], "below floor")
            else:
                data["skipped"] = "input limit"
            result["runs"][label] = data
            check(rpc("evm_revert", snap), "snapshot")
        return result


def inputs(spec, nodes):
    reference = spec["tests"]["two"]["steps"][-1]
    archive = clock20.restore(*fixtures(reference), nodes[32*4096:32*8192])
    check(digest(archive) == clock20.REFERENCE, "archived proof")
    return dict(archive=archive, cold=verified(HERE / "height304.bin", clock20.MEASURED))


if __name__ == "__main__":
    from .timing21 import REPEAT, REPEAT_SHA, RECEIPTS, RECEIPTS_SHA

    spec, code = build("cached")
    nodes = tree()
    proofs = inputs(spec, nodes)
    proofs["returning"] = verified(HERE / "repeat304.bin", json.loads(verified(REPEAT, REPEAT_SHA))["proofSha256"])
    expected = json.loads(verified(RECEIPTS, RECEIPTS_SHA))
    for depth in (12, 13, 14, 16):
        row = replay(spec, code, nodes, proofs, depth)
        check(row == expected[str(depth)], "receipt drift")
        print(json.dumps(row), flush=True)
