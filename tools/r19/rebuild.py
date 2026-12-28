"""Reproduce the Rule 19 fixtures offline in one disposable validator clone."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "work"
FIXTURES = ROOT / "fixtures/r19"
PIN = "bd0c6069bf03b4440a83034741d14a91654fd318"

# These runners expect a clean checkout and restore it before returning.
RUNNERS = {
    "outbox": ("outbox/rebuild.py",),
    "finality": ("finality/rebuild.py",),
    "network": ("fixtures/r19/network/replay.py",),
    "mirrors": ("-m", "mirrors.replay"),
    "wave": ("fixtures/r19/wave/rebuild.py",),
    "return-events": ("tools/r19/return_events/replay.py",),
    "receipts": ("tools/r19/return_events/replay.py", "--receipts"),
}
CHECKED = {"checked-schedule": None, "checked-network": "--network-log", "checked-assets": "--assets"}
OTHER = (*RUNNERS, "identity", "standing", "escrow", "gateway")
TASKS = (*CHECKED, *OTHER)


def rebuild(source, scratch, selected):
    checkout = scratch / "validator"
    env = dict(
        os.environ,
        GIT_ALLOW_PROTOCOL="file",
        GIT_NO_LAZY_FETCH="1",
        GIT_TERMINAL_PROMPT="0",
        CARGO_NET_OFFLINE="true",
        CARGO_TARGET_DIR=str(WORK / "validator-target"),
        CARGO_PROFILE_DEV_DEBUG="0",
        CARGO_PROFILE_TEST_DEBUG="0",
        CARGO_INCREMENTAL="0",
        RUSTUP_TOOLCHAIN="1.96.0",
    )
    env.pop("R19_IDENTITY_OUTPUT", None)
    env.pop("WRITE_GATEWAY_FIXTURE", None)

    def run(*args, cwd=checkout, **extra):
        subprocess.run(args, cwd=cwd, env={**env, **extra}, stdin=subprocess.DEVNULL, check=True)

    run("git", "clone", "--local", "--no-hardlinks", "--no-checkout", "--", source, checkout, cwd=ROOT)
    run("git", "-c", "core.autocrlf=false", "checkout", "--detach", PIN)

    def cargo(action, package, *args, **extra):
        run("cargo", "+1.96.0", action, "--offline", "--locked", "-j", "2", "-p", package, *args, **extra)

    # The profiles share one Cargo test binary. Each run checks the base
    # identity history, even when only a listed application is requested.
    profiles = [name for name in CHECKED if name in selected]
    if profiles:
        print("Rebuilding", *profiles, flush=True)
        flags = [CHECKED[name] for name in profiles if CHECKED[name]]
        run(sys.executable, "-B", "checked_schedule/rebuild.py", checkout, *flags, cwd=ROOT)
        for name in profiles:
            print(f"Reproduced {name}", flush=True)

    # Install the standalone tests only after all clean-checkout runners finish.
    execution = checkout / "crates/chain-exec"
    tests = execution / "tests"
    for task in OTHER:
        if task not in selected:
            continue
        print(f"Rebuilding {task}", flush=True)
        if task in RUNNERS:
            run(sys.executable, "-B", *RUNNERS[task], checkout, cwd=ROOT)
        elif task == "identity":
            target = checkout / "crates/chain-api/tests/bridge_identity"
            target.mkdir()
            for name in ("main.rs", "state.rs"):
                shutil.copyfile(ROOT / "identity/r19" / name, target / name)
            cargo("test", "chain-api", "--test", "bridge_identity",
                  R19_IDENTITY_EXPECTED=str(FIXTURES / "identity/vectors.json"))
        elif task == "standing":
            shutil.copy(ROOT / "standing/standing_export.rs", execution / "examples")
            cargo("run", "chain-exec", "--example", "standing_export", "--",
                  FIXTURES / "standing/reference.json")
        elif task == "escrow":
            shutil.copy(FIXTURES / "escrow/escrow_records.rs", tests)
            records = scratch / "records.json"
            cargo("test", "chain-exec", "--test", "escrow_records", ESCROW_RECORDS=str(records))
            if records.read_bytes() != (FIXTURES / "escrow/records.json").read_bytes():
                raise SystemExit("Escrow records differ from validator output")
        elif task == "gateway":
            for name in ("gateway.rs", "gateway.json"):
                shutil.copy(FIXTURES / "gateway" / name, tests)
            cargo("test", "chain-exec", "--test", "gateway")
        print(f"Reproduced {task}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="local public validator repository")
    parser.add_argument("--only", nargs="+", choices=TASKS, default=TASKS)
    args = parser.parse_args()
    if not args.validator.is_dir():
        parser.error("validator must be a local directory")
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as scratch:
        rebuild(args.validator.resolve(), Path(scratch), args.only)


if __name__ == "__main__":
    main()
