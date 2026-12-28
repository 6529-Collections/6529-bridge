"""Check a Keccak proof and model native rewards against local Anvil receipts."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
INDEXED = ROOT / "research" / "indexed"
SCHEMA = "bridge-demo-v2"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def version(executable, name, expected):
    try:
        banner = subprocess.check_output(
            [executable, "--version"], executable=executable, text=True,
            stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"Cannot run {name}. See docs/quickstart.md.") from error
    require(re.search(r"Version: " + re.escape(expected) + r"(?=\+|\s|$)", banner),
            f"Use {name} version {expected}.")


def check_inputs(profile, manifest):
    """Check the two calls for each step and the installation table before compiling."""
    files = {profile + ".bin": manifest["pageHash"]}
    for route in manifest["tests"].values():
        for step in route["steps"]:
            require(len(step["inputs"]) == 2, "Expected two calls per checkpoint.")
            for digest in step["inputs"]:
                require(re.fullmatch("[0-9a-f]{64}", digest), "Invalid fixture ID.")
                files[digest + ".abi"] = digest
    for name, digest in files.items():
        raw = (INDEXED / "fixtures" / name).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == digest, f"Fixture mismatch in {name}.")
    return len(files)


def preflight(profile, paid, manifest):
    require(sys.version_info >= (3, 12), "Use Python 3.12 or later.")
    try:
        from eth_abi import encode
        from eth_hash.auto import keccak
        keccak(encode(["uint256"], [0]))
    except (ImportError, OSError, RuntimeError) as error:
        raise ValueError("Install the packages in requirements-ci.lock.") from error
    version(shutil.which("anvil") or "anvil", "Anvil", "1.7.1")
    home = Path(os.environ["APPDATA"]) / "svm" if os.name == "nt" else Path.home() / ".svm"
    for compiler in ("0.8.30", "0.8.37"):
        key = "SOLC_" + compiler.replace(".", "_")
        exe = os.environ.get(key, str(home / compiler / ("solc-" + compiler)))
        version(exe, key, compiler)
    if paid:
        require((ROOT / "research/paid_relay/cycle.py").is_file(),
                "Missing paid relay module. Check out the integrated demo or use --verifier-only.")
    return {"fixtures": check_inputs(profile, manifest), "compilers": ["0.8.30", "0.8.37"],
            "anvil": "1.7.1", "python": sys.version.split()[0]}


def validate_payment(output, profile, manifest):
    result = json.loads(output)
    test = manifest["tests"]["two"]
    first, last = test["steps"]
    expected_statement = {
        "choice": "291585502ccf7293bb87095d92717d3ba421f572be6852835d8a907d8e462cac",
        "cached": "cad6d48f29267702e492e409505ab47cd1e16aa3604f0837386ad5e8e4f19a28",
    }[profile]
    gas = {"choice": 5_559_254, "cached": 5_535_452}[profile]
    require(isinstance(result, dict) and result["profile"] == profile
            and result["statement"] == expected_statement,
            "Unexpected publication.")
    require(result["gateGas"] == test["setup"] and result["initialGas"] == first["gas"]
            and result["directGas"] == last["gas"] and result["paidUpdateGas"] == gas
            and 0 < result["prepGas"] < gas and result["endpointGas"] > 0, "Unexpected gas.")
    reserve = 8975396 * 10**15
    payment = 380 * 10**18
    confirmed = gas - result["prepGas"]
    require(result["scenarios"] == {
        "scheduled": dict(confirmedGas=confirmed, nativePaid=payment, reserve=reserve-payment),
        "accelerated": dict(confirmedGas=confirmed, nativePaid=payment, reserve=reserve),
        "late": dict(confirmedGas=confirmed, nativePaid=0, reserve=reserve),
        "timeout": dict(confirmedGas=0, nativePaid=0, reserve=reserve),
    }, "Native settlement mismatch.")
    return result


def validate_verifier(output, profile, manifest):
    lines = [f"{profile} matched all eight creation hashes"]
    routes = {}
    for name, trial in manifest["tests"].items():
        steps = []
        for step in trial["steps"]:
            lines.append(f"{profile} {name} {step['height']} {step['gas']}")
            steps.append({k: step[k] for k in ("height", "gas", "root")})
        routes[name] = {"setupGas": trial["setup"], "steps": steps}
    require(output.splitlines() == lines, "Verifier report differs from the pinned routes.")
    return routes


def execute(profile, paid, manifest):
    args = ["research.paid_relay.cycle", profile] if paid else ["research.indexed.replay", profile]
    # Only these local modules can run. No URL, shell, user key or external chain is accepted.
    completed = subprocess.run([sys.executable, "-B", "-m", *args], cwd=ROOT, text=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    require(completed.returncode == 0, f"{args[0]} failed. Check the preceding diagnostics.")
    validate = validate_payment if paid else validate_verifier
    return validate(completed.stdout, profile, manifest)


def describe(report):
    print(f"Local {report['profile']} fixtures verified ({report['tools']['fixtures']} files).")
    if report["mode"] == "check":
        print("Prerequisites ready. No contracts ran.")
        return
    result = report["result"]
    if report["mode"] == "verifier":
        for name, route in result.items():
            heights = " -> ".join(str(step["height"]) for step in route["steps"])
            print(f"  {name}  {heights}   |   setup {route['setupGas']:,} gas"
                  f"   |   last update {route['steps'][-1]['gas']:,} gas")
        print("Verified all routes. No rewards in this run.")
        return
    print(f"Checkpoint statement   {result['statement']}")
    print(f"Ethereum publication   {result['paidUpdateGas']:,} gas")
    for name, outcome in result["scenarios"].items():
        print(f"  {name}   {outcome['nativePaid'] // 10**18} synthetic 6529 paid")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("choice", "cached"), default="choice")
    parser.add_argument("--check", action="store_true", help="check tools and fixtures only")
    parser.add_argument("--verifier-only", action="store_true", help="replay all unpaid routes")
    parser.add_argument("--json", action="store_true", help="emit one JSON object on stdout")
    opts = parser.parse_args(argv)
    paid = not opts.verifier_only
    mode = "check" if opts.check else ("paid" if paid else "verifier")
    report = dict(schema=SCHEMA, profile=opts.profile, mode=mode, ok=False)
    try:
        manifest = json.loads((INDEXED / (opts.profile + ".json")).read_bytes())
        report["tools"] = preflight(opts.profile, paid, manifest)
        if not opts.check:
            if not opts.json:
                print("Compiling contracts and replaying on a disposable local chain...", flush=True)
            report["result"] = execute(opts.profile, paid, manifest)
        report["ok"] = True
    except (KeyError, TypeError, OSError, ValueError) as error:
        report["error"] = str(error)
    if opts.json:
        print(json.dumps(report, sort_keys=True))
    elif report["ok"]:
        describe(report)
    else:
        print("Demo stopped. " + report["error"], file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
