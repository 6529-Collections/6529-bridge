"""Run the local algebraic, stateful and symbolic checks. No RPC or downloads."""

import argparse
import json
import os
import subprocess
import sys
from importlib.metadata import distribution, version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKS = {
    "1155SupplyById", "721CustodyFollowsOwner", "admissionWindow",
    "cannotSubstituteNonceOrPosition", "erc20LockRelease", "ethConservation",
    "exclusiveTerminalPath", "failedReceiverRestoresClaim", "native20MintBurn",
    "nativeWeightedThreshold", "oddOutbox", "rehashCannotChangeAmount",
}


def solver():
    package = distribution("z3-solver")
    for entry in package.files or ():
        if entry.name in ("z3.exe", "z3"):
            binary = Path(package.locate_file(entry)).resolve()
            if binary.is_file():
                return binary
    raise RuntimeError("z3-solver has no Z3 executable")


def check_report(report):
    results = [row for rows in report["test_results"].values() for row in rows]
    names = {row["name"].split("(")[0] for row in results}
    if report["exitcode"] or len(results) != len(CHECKS) or names != {"check_" + n for n in CHECKS}:
        raise RuntimeError("unexpected symbolic check list or exit code")
    for row in results:
        total, success, blocked = row["num_paths"]
        if not (total >= success > 0 and blocked == 0 and row["num_bounded_loops"] == 0
                and row["num_models"] == 0 and row["exitcode"] == 0):
            raise RuntimeError(f"failed or incomplete proof: {row['name']}")
    print(f"Checked {len(results)} Halmos results. No blocked paths or truncated loops.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", type=Path, default=ROOT / "work" / "formal")
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    if version("halmos") != "0.3.3" or version("z3-solver") != "4.12.6.0":
        raise RuntimeError("use the versions in formal/requirements.txt")
    binary = solver()
    env = dict(os.environ, PATH=str(binary.parent) + os.pathsep + os.environ["PATH"],
               TMP=str(work), TEMP=str(work), TMPDIR=str(work), FOUNDRY_OFFLINE="true",
               PYTHONUTF8="1", RAYON_NUM_THREADS="2", FOUNDRY_THREADS="2", FOUNDRY_PROFILE="default")

    def run(*command):
        subprocess.run(command, cwd=ROOT, env=env, check=True)

    run(sys.executable, "formal/properties.py")
    run("forge", "fmt", "--check", "test/Invariant.t.sol", "test/Symbolic.t.sol")
    run("forge", "test", "--offline", "-j", "2", "--out", str(work / "out"),
        "--cache-path", str(work / "cache"), "--match-contract", "^Bridge(Invariant|Symbolic)Test$",
        "--fuzz-seed", "0x6529", "-vv")
    out = (work / "halmos-out").as_posix()
    env.update(FOUNDRY_OUT=out, FOUNDRY_CACHE_PATH=(work / "halmos-cache").as_posix())
    report = work / "proofs.json"
    run(sys.executable, "-m", "halmos", "--contract", "BridgeSymbolicTest",
        "--solver-command", binary.name, "--solver-threads", "2",
        "--solver-timeout-branching", "100ms", "--solver-timeout-assertion", "90s",
        "--loop", "16", "--panic-error-codes", "*", "--forge-build-out", out,
        "--no-status", "--json-output", str(report))
    check_report(json.loads(report.read_text(encoding="utf-8")))


if __name__ == "__main__":
    main()
