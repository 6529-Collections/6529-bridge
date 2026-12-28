"""Compiler-only experiment for three modules of the pinned cached verifier."""
from eth_hash.auto import keccak

from research.indexed.compile_lab import HERE, MODULES, check, compile_units, digest, verified


OLD = (
    "76b7e1cd8bb84405c949ad7d02be3e81629a640da3845c8e40ff049802c1580e",
    "2b383e1af8c50f7094af46d5aab6c7f56428aea44fd23a5818457e8a84fbce33",
    "ba239c498d6c20e45fb315aa3088746ba2ed651197e4121d9a70757cbd108acf",
)


CREATION = {
    "P128KeccakGkrModule": "5e1bf176aa005b9641465f389934c48b35b5d7c5ac78eb0e433994f3833a124f",
    "P128LogUpGkrModule": "ac2d675edadafaa1767a252b6f7e8348b9cf87bbd4d8c40e89e0f8b1674afb24",
    "P128Stage3AirModule": "dc295963fb63ab189363ef92b4e67a217a20386f29519d483ce69485bbc3267d",
}


def optimize(spec, code, sources):
    """Return new code and gate sources. Keep the existing WHIR and initial verifier."""
    modules = {}
    for path, pin in spec["modules"].items():
        filename = path.split("/")[-1]
        data = sources["research/indexed/" + filename]
        if digest(data) != pin:
            data = verified(HERE / "program" / filename, pin)
        modules[path] = data
    names = {n: "src/" + n + ".sol" for n in MODULES[:3]}
    meta = {}
    optimized = compile_units("0.8.30", modules, names, metadata=meta, module_runs=1_000_000)
    b = "research/indexed/Burst.sol"
    gate = sources[b]
    for name, old in zip(names, OLD, strict=True):
        obj = meta[name][0]
        runtime = bytes.fromhex(obj["object"])
        check(not obj["immutableReferences"] and 0 < len(runtime) <= 24576, "module runtime")
        check(gate.count(old.encode()) == 1, "module binding")
        new = keccak(runtime).hex()
        check(digest(optimized[name]) == CREATION[name], "compiler drift " + name)
        gate = gate.replace(old.encode(), new.encode())
    return {**code, **optimized}, {**sources, b: gate}
