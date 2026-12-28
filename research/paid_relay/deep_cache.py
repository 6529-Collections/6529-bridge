"""Offline depth-14 variant of the indexed paid gate with its original 304 proof.

Pass the fixed-through16.bin for the width-35 program. The range archive
uses a different program and fails the pin check. Never execute archived code.
"""
import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import sys

from eth_abi import decode, encode
from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE, ROOT, MODULES, build, check, compile_units, digest, verified
from research.indexed.replay import local, selector
from research.indexed.state_machine import Step, raw, word
from .combined import PINS, floor
from .cycle import compare, verify_storage
from .trial import ARGS, Trial, call


TABLE = "9d6b3bcf0c94e697d403ce347f9fecade6c244acf2eb37216d1cf6e6fbf7df8d"
FIXED = raw("ea8072329512103d61fbe8ddf477c682a36c2bae75c91747bcb151aaa2f6200f")
OLD_RUNTIME = "7abb46c11c16574e0163e6c943216ebcbe287ecce7f33edfc5b7d746d532d285"
NEW_RUNTIME = "1689f3fa72eae9722faebef2060b3a44ea8a92382e6e28980a661c459ad963b0"
WHIR = "61e0c346ada9f43b2bd3fbff670af141094a3071fa9d6560972bd7935dc0bbab"
GATE = "f9f000f4b96d3703a94199809528d90560ef2c30b9b6aa4786095ef44ff8da4d"
RUNTIME = "eb61337d861169314ba30e31cd5a1a78d2b2a6a8736db5ae4faedb9850e4dce3"
MANIFEST = "20c4067168e2f2900aadb405dbb69406f9a5cdb1c9803dd968fef65df9a8ec68"


def build_deep(spec):
    original, code = build("cached")
    check(original == spec, "cached manifest")
    sources = {}
    for name, expected in spec["sources"].items():
        path = HERE / "cached/Burst.sol" if name == "research/indexed/Burst.sol" else ROOT / name
        data = path.read_bytes()
        if name == "research/indexed/P128WhirModule.sol":
            data = data.replace(b"PAGE_BITS = 9;", b"PAGE_BITS = 12;")
        check(digest(data) == expected, name)
        sources[name] = data

    modules = {}
    for name, expected in spec["modules"].items():
        filename = Path(name).name
        data = sources["research/indexed/" + filename]
        if digest(data) != expected:
            data = verified(HERE / "program" / filename, expected)
        modules[name] = data
    # Only change the authenticated page depth and the corresponding two
    # runtime bindings. The initial checkpoint uses its original verifier.
    whir = "src/P128WhirModule.sol"
    check(modules[whir].count(b"PAGE_BITS = 12;") == 1, "page configuration")
    modules[whir] = modules[whir].replace(b"PAGE_BITS = 12;", b"PAGE_BITS = 14;")
    sources["research/indexed/P128WhirModule.sol"] = modules[whir]
    compiled = compile_units("0.8.30", modules, {n: "src/" + n + ".sol" for n in MODULES})
    check(all(code[n] == compiled[n] for n in MODULES[:-1]), "unrelated verifier changed")
    code.update(compiled)
    check(digest(code[MODULES[-1]]) == WHIR, "depth-14 module")
    burst = "research/indexed/Burst.sol"
    check(sources[burst].count(OLD_RUNTIME.encode()) == 2, "runtime bindings")
    sources[burst] = sources[burst].replace(OLD_RUNTIME.encode(), NEW_RUNTIME.encode())
    native = "research/paid_relay/NativeGate.sol"
    sources[native] = verified(ROOT / native, "3b7c6edcb8d92c8a0cdf7a8a554cc8d05440d9ab06bf2a7e330f10b6dd1dbb79")
    code["Burst"] = compile_units("0.8.37", sources, {"NativeGate": native})["NativeGate"]
    check(digest(code["Burst"]) == GATE, "integrated gate creation")
    return code


def table(path, spec):
    nodes = word(0) + verified(path, TABLE)
    check(len(nodes) == 32 << 17 and nodes[32:64] == FIXED, "width-35 program")
    check(nodes[32*4096:32*8192] == verified(HERE / "fixtures/cached.bin", spec["pageHash"]),
          "different depth-12 table")
    for i in range(1, 1 << 14):
        check(keccak(nodes[64*i:64*i+64]) == nodes[32*i:32*i+32], "page tree")
    return nodes


def install(trial, code, nodes):
    addresses = {}
    setup = 0
    for name in (*MODULES, "Initial", "RosterLite", "Trial", "Burst"):
        image = code[name]
        if name == "Burst":
            image += encode(["address"] * 3, [addresses[n] for n in ("RosterLite", "Trial", MODULES[-1])])
        addresses[name], gas = trial.send(image, int(name == "Initial"))
        setup += gas
    paths = addresses[MODULES[-1]]
    runtime = raw(trial.rpc("eth_getCode", paths, "latest"))
    check(keccak(runtime).hex() == NEW_RUNTIME and trial.read(paths, "PAGE_BITS()") == word(14), "module")
    page_cost = 0
    for i in range(32):
        start = (16384 + 512 * i) * 32
        data = nodes[start:start + 16384]
        j = 32 + i
        branch = []
        while j > 1:
            off = (j ^ 1) * 32
            branch.append(nodes[off:off + 32])
            j >>= 1
        packet = call("install(uint256,bytes,bytes32[])", i, data, branch)
        page_cost += trial.send(packet, (i + 1) % 3, paths)[1]
        page = "0x" + trial.read(paths, "fixedPage(uint256)", i)[12:].hex()
        check(raw(trial.rpc("eth_getCode", page, "latest")) == b"\x00" + data, "page contents")
    return addresses["Burst"], setup + page_cost, page_cost


def shorten(first, nodes):
    """Replace only the last two levels of the fixed path by installed pages."""
    args = decode(ARGS, first[4:])
    frame, evidence = args[-2:]
    check(encode(ARGS, args) == first[4:] and len(frame) == 1284 and frame[:32] == FIXED, "frame")
    queries = [int.from_bytes(frame[i:i + 4], "big") for i in range(96, 164, 4)]
    check(queries == sorted(set(queries)), "query order")
    keep = 0
    omitted = bytearray()
    indices = {(1 << 32) + q for q in queries}
    for depth in range(32, 12, -1):
        for index in sorted(indices, reverse=True):
            if (index ^ 1) in indices:
                continue
            if depth > 14:
                keep += 1
            else:
                pos = 32 * (index ^ 1)
                omitted.extend(nodes[pos:pos + 32])
        indices = {i >> 1 for i in indices}
    end = 2 + 32 * int.from_bytes(evidence[:2], "big")
    cut = 2 + keep * 32
    check(omitted and evidence[cut:end] == omitted, "fixed path differs from installed tree")
    record = keep.to_bytes(2, "big") + evidence[2:cut] + evidence[end:]
    return first[:4] + encode(ARGS, [*args[:-1], record])


def crossover(profile, setup, boot, paid):
    """Arithmetic only. The fixture itself stops at height 304."""
    base_setup, base_boot, _, base_paid, _ = PINS[profile]
    premium = setup + boot - base_setup - base_boot
    saving = base_paid - paid
    check(premium > 0, "installation premium")
    return dict(initialPremiumGas=premium, updateSavingGas=saving,
                hypotheticalBreakEvenUpdates=(premium + saving - 1) // saving if saving > 0 else None)


def experiment(path):
    spec = json.loads(verified(HERE / "cached.json", MANIFEST))
    nodes = table(path, spec)
    test = spec["tests"]["two"]
    first, step = (Step.load(s, test["latest"]) for s in test["steps"])
    prepare = shorten(step.first, nodes)
    confirm = selector("confirmPaid(bytes,bytes)") + step.last[4:]
    code = build_deep(spec)
    with local(timestamp=step.native_ms // 1000 + 7100) as rpc:
        trial = Trial(rpc)
        gate, setup, page_cost = install(trial, code, nodes)
        runtime = raw(rpc("eth_getCode", gate, "latest"))
        check(0 < len(runtime) <= 24576 and keccak(runtime).hex() == RUNTIME, "integrated runtime")
        boot = trial.send(first.first, 0, gate)[1] + trial.send(first.last, 1, gate)[1]
        check(trial.read(gate, "latest()") == first.state, "initial checkpoint")
        parent = trial.read(gate, "accepted()")
        statement = keccak(trial.read(gate, "domain()") + parent + step.claim)
        prep = trial.send(prepare, 1, gate)[1]
        check(trial.read(gate, "pending(bytes32)", statement) == word(1)
              and trial.read(gate, "accepted()") == parent, "preparation")
        snap = rpc("evm_snapshot")
        rpc("evm_setNextBlockTimestamp", step.native_ms // 1000 + 7200)
        direct = prep + trial.send(step.last, 2, gate)[1]
        check(trial.read(gate, "latest()") == step.state and trial.read(gate, "accepted()") == statement,
              "direct publication")
        verify_storage(rpc, gate, keccak(runtime), statement, b"")
        check(rpc("evm_revert", snap), "restore pending")
        result = compare(trial, gate, step, parent, statement, integrated=True)
        paid = prep + result["scenarios"]["scheduled"]["confirmedGas"]
        check(paid == prep + result["scenarios"]["accelerated"]["confirmedGas"], "paid update gas")
        check(floor(prepare) <= prep and floor(confirm) <= paid - prep and direct < paid, "gas bounds")
        check((setup, page_cost, boot, prep, direct, paid, floor(prepare) + floor(confirm)) ==
              (147_002_208, 118_470_348, 6_632_115, 1_550_723, 5_473_417, 5_525_874, 5_316_650),
              "depth-14 gas drift")
        check(statement.hex() == "f2676b17b735c4b0362e015ed75ffd9b77fa721554b96a9a3a1980266b6a7600"
              and keccak(confirm[4:]).hex() == "80f47c2de62997f28413afe38923e86ecbd52bdf149290412e6b9835fcefa8bb",
              "target or output drift")
        return dict(gateGas=setup, pageGas=page_cost, initialGas=boot, prepGas=prep, directGas=direct,
                    paidUpdateGas=paid, floorGas=floor(prepare) + floor(confirm),
                    preparationBytes=len(prepare), removedBytes=len(step.first) - len(prepare),
                    confirmationBytes=len(confirm), outputHash=keccak(confirm[4:]).hex(),
                    runtimeHash=keccak(runtime).hex(),
                    comparisons={p: crossover(p, setup, boot, paid) for p in ("cached", "choice")},
                    **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixed_table", type=Path)
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        result = experiment(args.fixed_table)
    print(json.dumps(result, indent=2, sort_keys=True))
