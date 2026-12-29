"""Rebuild the eight pinned lab contracts without network or prebuilt bytecode."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MODULES = ("P128KeccakGkrModule", "P128LogUpGkrModule", "P128Stage3AirModule", "P128WhirModule")


def check(ok, label):
    if not ok:
        raise ValueError(label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verified(path, expected):
    raw = path.read_bytes()
    check(digest(raw) == expected, str(path))
    return raw


def compile_units(version, sources, names, *, metadata=None, gate_runs=1, module_runs=2000):
    if module_runs != 2000:
        check(version == "0.8.30" and set(names) == set(MODULES[:3]) and module_runs == 1_000_000,
              "nonstandard module compilation")
    if gate_runs != 1:
        check(version == "0.8.37" and set(names) == {"NativeGate"} and gate_runs == 1_000_000,
              "nonstandard compilation")
    home = Path(os.environ["APPDATA"]) / "svm" if os.name == "nt" else Path.home() / ".svm"
    exe = os.environ.get("SOLC_" + version.replace(".", "_"), str(home / version / ("solc-" + version)))
    label = subprocess.check_output([exe, "--version"], executable=exe, text=True, timeout=10)
    check("Version: " + version + "+" in label, "wrong compiler")
    outputs = ["evm.bytecode.object", "evm.deployedBytecode.object", "evm.deployedBytecode.immutableReferences"]
    if metadata is not None:
        outputs += ["evm.deployedBytecode.sourceMap", "evm.deployedBytecode.generatedSources"]
    selection = {p: {n: outputs} for n, p in names.items()}
    settings = dict(optimizer=dict(enabled=True, runs=module_runs if version == "0.8.30" else gate_runs),
                    viaIR=True, evmVersion="prague", outputSelection=selection)
    if version == "0.8.37":
        settings["metadata"] = {"bytecodeHash": "none"}
    request = dict(language="Solidity", settings=settings,
                   sources={k: {"content": v.decode()} for k, v in sources.items()})
    result = subprocess.run([exe, "--standard-json"], executable=exe, input=json.dumps(request).encode(),
                            capture_output=True, check=True, timeout=300)
    out = json.loads(result.stdout)
    for e in out.get("errors", []):
        check(e["severity"] != "error", e["formattedMessage"])
    if metadata is not None:
        files = {attrs["id"]: (path, sources[path]) for path, attrs in out["sources"].items()}
        for name, path in names.items():
            metadata[name] = (out["contracts"][path][name]["evm"]["deployedBytecode"], files)
    return {n: bytes.fromhex(out["contracts"][p][n]["evm"]["bytecode"]["object"]) for n, p in names.items()}


def gate_sources(profile, spec, *, current=False):
    """Preserve the original source bytes for the published cost and relay experiments."""
    gate = {}
    for name, expected in spec["sources"].items():
        file = ROOT / name
        if profile == "cached" and file == HERE / "Burst.sol":
            file = HERE / "cached/Burst.sol"
        if not current and file.name in ("Burst.sol", "Historical.sol"):
            file = HERE / "archive" / file.relative_to(HERE)
        raw = file.read_bytes()
        if profile == "cached" and file == HERE / "P128WhirModule.sol":
            raw = raw.replace(b"PAGE_BITS = 9;", b"PAGE_BITS = 12;")
        check(digest(raw) == expected, name)
        gate[name] = raw
    return gate


def manifest(profile, *, current=False):
    check(profile in ("choice", "cached"), "profile")
    spec = json.loads((HERE / (profile + ".json")).read_bytes())
    if current:
        pins = json.loads((HERE / "routing.json").read_bytes())[profile]
        spec["sources"].update(pins["sources"])
        spec["creation"]["Burst"] = pins["creation"]
        for route, test in spec["tests"].items():
            test["setup"] = pins["setup"]
            for step, gas in zip(test["steps"], pins["gas"][route], strict=True):
                step["gas"] = gas
    return spec


def build(profile, *, metadata=None, current=False):
    spec = manifest(profile, current=current)
    gate = gate_sources(profile, spec, current=current)
    modules = {}
    for path, expected in spec["modules"].items():
        name = Path(path).name
        data = gate["research/indexed/" + name]
        if digest(data) != expected:
            data = verified(HERE / "program" / name, expected)
        modules[path] = data
    code = compile_units("0.8.30", modules, {n: "src/" + n + ".sol" for n in MODULES}, metadata=metadata)
    first = HERE / ("program/P128WhirModule.sol" if profile == "choice" else "cached/Initial.sol")
    initial = {"src/P128Field.sol": modules["src/P128Field.sol"],
               "src/P128WhirModule.sol": verified(first, spec["initial"])}
    initial_meta = {} if metadata is not None else None
    code["Initial"] = compile_units("0.8.30", initial, {MODULES[-1]: "src/P128WhirModule.sol"},
                                    metadata=initial_meta)[MODULES[-1]]
    if metadata is not None:
        metadata["Initial"] = initial_meta[MODULES[-1]]
    # The reader predates Burst and the proof modules. Their presence changes
    # via-IR code generation. Compile with the same input sets as the pilot.
    native = {k: v for k, v in gate.items() if not k.startswith("research/indexed/P128")
              and k != "research/indexed/Burst.sol"}
    trial = "research/indexed/Trial.sol"
    roster_pin = b"ee1a270829bc07caadf9b56559ece3023c41f61876efd0b4cd4e792a1b818ca7"
    check(native[trial].count(roster_pin) == 1, "roster binding")
    # RosterLite imports the Trial types. The reader itself is compiled only
    # after the actual roster runtime hash has been bound.
    first_pass = dict(native, **{trial: native[trial].replace(roster_pin, b"78"*32)})
    units = {"RosterLite": first_pass, "Trial": native, "Burst": gate}
    for n in ("RosterLite", "Trial", "Burst"):
        code.update(compile_units("0.8.37", units[n], {n: "research/indexed/" + n + ".sol"}, metadata=metadata))
    check(code.keys() == spec["creation"].keys(), "incomplete build")
    for n, raw in code.items():
        check(digest(raw) == spec["creation"][n], "compiler output " + n + " " + digest(raw))
    print(profile, "matched all eight creation hashes", flush=True)
    return spec, code


if __name__ == "__main__":
    import sys
    build(sys.argv[1])
