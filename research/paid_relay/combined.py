"""Compare the separate receipt endpoint with inheritance on a fresh deployment."""
import argparse
from contextlib import redirect_stdout
import json
import sys

from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE, ROOT, build, compile_units, digest
from research.indexed.replay import install, local, selector
from research.indexed.state_machine import Step, check, raw
from .cycle import compare, verify_storage
from .budget import GAS
from .trial import Trial


# Gas limits and runtime hashes apply to this bounded, fresh deployment.
PINS = {
    "choice": (32_163_035, 6_703_394, 1_552_860, 5_527_887,
               "50282681d61193f46c9dad9473a97a26e21eb3ac1ad41ffae530bedd4dfc2cdf"),
    "cached": (58_134_228, 6_632_115, 1_528_936, 5_504_087,
               "14cfea48ba5372f2d4e7b2501954afcdfcc02725f8c88bc11726346a7acfcdf7"),
}


TUNED = (59_009_416, 6_630_467, 1_526_441, 5_499_884,
         "e8e83ac708bdcbd0db98a1e4d686444418aa798f6cfbf3467abf80ca3064bb6c")


def floor(packet):
    """Prague calldata floor for one ordinary call, including its base cost."""
    return 21_000 + 10 * (4 * len(packet) - 3 * packet.count(0))


MODULE_TUNE = (60_077_919, 6_460_522, 1_526_441, 5_396_231,
               "dea9ac88ca34d3376c74f846929c51059531d1faba89e0856bdeaa891daa6fb5")


def gate_sources(profile, spec):
    name = "research/paid_relay/NativeGate.sol"
    sources = {name: (ROOT / name).read_bytes()}
    for path, expected in spec["sources"].items():
        source = (ROOT / path).read_bytes()
        if profile == "cached":
            if path == "research/indexed/Burst.sol":
                source = (HERE / "cached/Burst.sol").read_bytes()
            if path == "research/indexed/P128WhirModule.sol":
                source = source.replace(b"PAGE_BITS = 9;", b"PAGE_BITS = 12;")
        check(digest(source) == expected, path)
        sources[path] = source
    return sources


def compile_gate(profile, spec, *, tuned=False, sources=None):
    name = "research/paid_relay/NativeGate.sol"
    if sources is None:
        sources = gate_sources(profile, spec)
    return compile_units("0.8.37", sources, {"NativeGate": name},
                         gate_runs=1_000_000 if tuned else 1)["NativeGate"]


def exercise(profile, *, capture=None, grid=False, tuned=False, modules=False):
    check(not modules or tuned, "gate tuning required")
    check(not tuned or (profile == "cached" and capture is None and not grid), "tuning is gas-only")
    pins = TUNED if tuned else PINS[profile]
    spec, code = build(profile)
    sources = gate_sources(profile, spec)
    if modules:
        from .module_build import optimize
        code, sources = optimize(spec, code, sources)
        pins = MODULE_TUNE
    code["Burst"] = compile_gate(profile, spec, tuned=tuned, sources=sources)
    test = spec["tests"]["two"]
    first, step = (Step.load(s, test["latest"]) for s in test["steps"])
    with local(timestamp=step.native_ms // 1000 + 7100) as rpc:
        trial = Trial(rpc)
        addresses, setup = install(profile, spec, code, trial.send)
        gate = addresses["Burst"]
        runtime = raw(rpc("eth_getCode", gate, "latest"))
        check(0 < len(runtime) <= 24576, "runtime length")
        boot = trial.send(first.first, 0, gate)[1] + trial.send(first.last, 1, gate)[1]
        parent = trial.read(gate, "accepted()")
        statement = keccak(trial.read(gate, "domain()") + parent + step.claim)
        prep = trial.send(step.first, 1, gate)[1]
        snap = rpc("evm_snapshot")
        rpc("evm_setNextBlockTimestamp", step.native_ms // 1000 + 7200)
        direct = prep + trial.send(step.last, 2, gate)[1]
        check(trial.read(gate, "accepted()") == statement and trial.read(gate, "latest()") == step.state,
              "direct publication")
        verify_storage(rpc, gate, keccak(runtime), statement, b"")
        trial.send(selector("confirmPaid(bytes,bytes)") + step.last[4:], 1, gate, reject=selector("Duplicate()"))
        check(rpc("evm_revert", snap), "restore pending")
        result = compare(trial, gate, step, parent, statement, capture=capture, integrated=True, grid=grid)
        total = prep + result["scenarios"]["scheduled"]["confirmedGas"]
        check(total == prep + result["scenarios"]["accelerated"]["confirmedGas"], "different paths")
        paid = selector("confirmPaid(bytes,bytes)") + step.last[4:]
        lower = floor(step.first) + floor(paid)
        check((setup, boot, prep, total, keccak(runtime).hex()) == pins, "deployment or payment drift")
        if modules:
            check(direct == total == prep + floor(paid) == prep + floor(step.last), "confirmation floor")
        else:
            check(direct < total, "delivery recording cost")
        check(floor(step.first) <= prep and floor(paid) <= total - prep and total < GAS[profile],
              "cost comparison")
        label = "modules" if modules else "tuned" if tuned else profile
        return dict(profile=label, gateGas=setup, initialGas=boot, prepGas=prep, paidUpdateGas=total,
                    floorGas=lower, deltaGas=GAS[profile] - total,
                    directGas=direct, runtimeBytes=len(runtime), runtimeHash=keccak(runtime).hex(), **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("choice", "cached"))
    parser.add_argument("--tuned", action="store_true")
    parser.add_argument("--modules", action="store_true")
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        result = exercise(args.profile, tuned=args.tuned, modules=args.modules)
    print(json.dumps(result, indent=2))
