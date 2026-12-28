"""Run one height-304 proof against the compact paid gate on local Prague."""
import argparse
from contextlib import redirect_stdout
from dataclasses import replace
import json
from pathlib import Path
import sys
from time import perf_counter_ns

from eth_abi import decode
from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE, build, check, digest, verified
from research.indexed.replay import install, local, selector
from research.indexed.state_machine import Step, raw, word
from .bond_run import SOURCE, TARGET, start, settle
from .combined import floor, compile_gate
from . import ordered20, pack20
from .proving_cost import restore
from .cycle import verify_receipt, verify_storage
from .finalized import check_rows
from .native_pair import recorder
from .payout_check import GATE, ROUTES, ORDERED, RUNTIMES
from .range_replay import pack_calls
from .trial import ARGS, Trial
from .wire19 import PINS, compile_wire, stage

IV = raw("063a7a6d171bcbaef6cac2e9f5bbc2f5b04704e2db51089c3012973bbb0f989c")
NODES = "9d6b3bcf0c94e697d403ce347f9fecade6c244acf2eb37216d1cf6e6fbf7df8d"
MEASURED = "a26d808ad5daccd1c9ef1677ea92af34d9bacc0c187410b0e19ba714bd4b950f"
REFERENCE = "a0678a4a0780680e1c034e4c5d713f8504a47d26ecb095b7d822da2e1b70cca1"


PINS20 = {
    "compact": PINS["modules"][:3],
    "dictionary": (60_077_207, 7_181_529, 5_295_348),
    "ordered12": (60_015_381, 7_181_529, 5_285_806),
    "ordered14": (148_476_441, 7_181_529, 5_291_593),
    "ordered16": (502_485_413, 7_181_529, 5_267_191),
}


def tree(spec, folder):
    page = verified(HERE / "fixtures/cached.bin", spec["pageHash"])
    if folder is not None:
        nodes = word(0) + verified(folder / "fixed-through16.bin", NODES)
        check(nodes[4096*32:8192*32] == page, "different page")
        return nodes
    # Offline CI needs only the committed bottom level for depth 12.
    nodes = bytearray(len(page)) + page
    for i in range(4095, 0, -1):
        nodes[i*32:i*32+32] = keccak(bytes(nodes[i*64:i*64+64]))
    return bytes(nodes)


def package(trial, gate, step, folder, prior, kind, nodes):
    """The cached ABI supplies the native claim. Replace all three proof-dependent fields."""
    if folder is None:
        proof = verified(Path(__file__).with_name("height304.bin"), MEASURED)
    else:
        proof = (folder / "proof.bin").read_bytes()
    check(36928 < len(proof) < 200000 and step.height == 304, "wrong profile")
    depth = int(kind[7:]) if kind.startswith("ordered") else 12
    a, b = pack_calls(trial, gate, step, proof, nodes, IV, 32, 36928, step.first, step.last, table_depth=depth)
    frame, paths = decode(ARGS, a[4:])[-2:]
    report, short = decode(["bytes", "bytes"], b[4:])
    check(len(frame) == 128 + 68*17 and len(report) == 584, "wrong frame size")
    size = 32 << depth
    check(restore(a, b, nodes[size:2*size]) == proof, "lossy proof transport")
    if digest(proof) == REFERENCE and depth == 12:
        check((a, b) == (step.first, step.last), "reference packing drift")
    wire = stage(a) if kind == "compact" else pack20.stage(
        prior.first, a, decode(["bytes", "bytes"], prior.last[4:])[0])
    paid = selector("confirmPaid(bytes,bytes)") + b[4:]
    details = dict(proofSha256=digest(proof), rawProofBytes=len(proof), confirmationProofBytes=len(short),
                   recordBytes=len(paths), queryBytes=len(frame), reportBytes=len(report),
                   wireBytes=[len(wire), len(paid)], wireSha256=[digest(wire), digest(paid)],
                   floors=[floor(wire), floor(paid)], referenceProof=digest(proof) == REFERENCE)
    return wire, paid, details


def replay(folder, kind="compact", *, wait=None):
    spec, original = build("cached")
    check(kind in PINS20, "unknown verifier")
    ordered = kind in ORDERED
    nodes = tree(spec, None if wait else folder)
    if ordered:
        depth = int(kind[7:])
        code, whir = ordered20.build_gate(spec, original, depth)
        check(len(nodes) >= 64 << depth, "needs full fixed table")
    elif kind == "dictionary":
        code, units = pack20.sources(spec, original)
        code["Burst"] = compile_gate("cached", spec, tuned=False, sources=units)
    else:
        check(kind == "compact", "profile")
        code = compile_wire(spec, original, modules=True)
    test = spec["tests"]["two"]
    first, next_step = [Step.load(row, test["latest"]) for row in test["steps"]]
    setup_pin, initial_pin, paid_pin = PINS20[kind]
    with local(timestamp=SOURCE+7100) as rpc:
        trial = Trial(rpc)
        if ordered:
            addresses, setup, _ = ordered20.install(trial, code, nodes, depth, whir)
        else:
            addresses, setup = install("cached", spec, code, trial.send)
        gate = addresses["Burst"]
        runtime = keccak(raw(rpc("eth_getCode", gate, "latest")))
        check(gate == GATE, "gate address")
        domain = trial.read(gate, "domain()")
        route = keccak(keccak(b"6529.Checkpoint.Rehearsal.v1") + first.state[:32] + word(31337)
                       + raw(gate)*2 + runtime + domain)
        check(runtime == raw(RUNTIMES[kind]) and route == raw(ROUTES[kind]), "wrong verifier")
        target = replace(TARGET, route=route)
        initial = trial.send(first.first, 0, gate)[1] + trial.send(first.last, 1, gate)[1]
        if ordered:
            parent = keccak(domain + word(0) + first.claim)
            target = replace(target, parent=parent, statement=keccak(domain + parent + next_step.claim))
            check((target.parent, target.statement) == tuple(map(raw, ORDERED[kind])), "domain drift")
        check(setup == setup_pin and initial == initial_pin, "installation cost")
        check(trial.read(gate, "accepted()") == target.parent,
              "bootstrap drift")
        check(keccak(domain + target.parent + next_step.claim) == target.statement, "statement")
        # The local delivery clock tests payment eligibility independently of elapsed time.
        worker = "0x" + "11"*20
        auction = start("scheduled", worker, target=target, windowed=True)
        if wait:
            wait(rpc)
        begin = perf_counter_ns()
        if wait:
            full = tree(spec, folder)
            check(full[:len(nodes)] == nodes, "new table differs from installed pages")
            nodes = full
        wire, paid, report = auction.dispatch(worker, lambda _: package(trial, gate, next_step, folder, first, kind, nodes))
        output = keccak(paid[4:])
        t = auction.choice+60
        auction.ledger.at(t)
        auction.submit(worker, output)
        ready = perf_counter_ns()
        rpc("evm_setNextBlockTimestamp", t+1)
        prep = trial.send(wire, 1, gate)[1]
        check(trial.read(gate, "accepted()") == target.parent and
              trial.read(gate, "pending(bytes32)", target.statement) == word(1), "preparation")
        current = int(rpc("eth_blockNumber"), 16)
        height = (current // 32 + 1) * 32
        for _ in range(height-current-1):
            rpc("evm_mine")
        rpc("evm_setNextBlockTimestamp", t+480)
        confirm = trial.send(paid, 2, gate)[1]
        delivered = perf_counter_ns()
        receipt = trial.receipt
        check(trial.read(gate, "latest()") == next_step.state and trial.read(gate, "accepted()") == target.statement
              and trial.read(gate, "pending(bytes32)", target.statement) == word(0), "terminal checkpoint")
        fact = verify_receipt(rpc, receipt, gate, target, output, trial.users[2], combined_step=next_step)
        check(fact.delivered == t+480, "delivery time")
        cases = {}
        recorder(cases)("scheduled", rpc, gate, runtime, gate, next_step, target, output, t, auction.deadline,
                        receipt, fact)
        row = cases["scheduled"]
        check(verify_storage(rpc, gate, runtime, target.statement, raw(row["value"])) == fact.observed,
              "delivery storage")
        head = check_rows(cases, height, kind=kind)["scheduled"]
        resolved = settle(auction, row, head, kind)
        checked = perf_counter_ns()
        trial.send(paid, 1, gate, reject=selector("Duplicate()"))
        check(trial.read(gate, "accepted()") == target.statement, "duplicate changed checkpoint")
        if report["referenceProof"]:
            check(prep+confirm == paid_pin, "reference receipt drift")
        check(prep >= report["floors"][0] and confirm >= report["floors"][1], "floor mismatch")
        report.update(profile=kind, height=height, installedGas=setup, initialGas=initial, prepareGas=prep, confirmGas=confirm,
                      paidGas=prep+confirm, repeatedGas=int(trial.receipt["gasUsed"], 16),
                      statement=target.statement.hex(), output=output.hex(), publishedRoot=next_step.root.hex(),
                      runtimeHash=runtime.hex(), nativePaid=resolved["paid"], packingUs=(ready-begin)//1000,
                      deliveryUs=(delivered-ready)//1000, payoutCheckUs=(checked-delivered)//1000)
        if wait:
            report.update(readyNs=ready, deliveredNs=delivered, checkedNs=checked)
        if report["proofSha256"] == MEASURED:
            evidence = json.loads(Path(__file__).with_name("timing20.json").read_bytes())
            check(evidence["proofSha256"] == MEASURED, "timing record")
            for key, value in evidence["receipts"][kind].items():
                check(report[key] == value, "measured receipt drift " + key)
            for key in ("publishedRoot", "output", "rawProofBytes", "confirmationProofBytes"):
                check(report[key] == evidence["update"][key], "delivery drift " + key)
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", help="Width-35 final prover output directory")
    parser.add_argument("--profile", choices=PINS20, default="ordered12")
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        summary = replay(args.directory, args.profile)
    print(json.dumps(summary, indent=2))
