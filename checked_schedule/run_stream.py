"""Run a local validator stream with a separate observer. No Ethereum connection."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from rebuild import HERE, PIN, add_dependency, check_checkout, install

WORK = HERE.parent / "work"


def build(source, directory):
    checkout = directory / "validator"
    env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0",
               CARGO_NET_OFFLINE="true", CARGO_PROFILE_TEST_DEBUG="0", CARGO_INCREMENTAL="0")
    env.setdefault("CARGO_TARGET_DIR", str(WORK / "validator-target"))

    def run(*args, **kwargs):
        return subprocess.run(args, env=env, stdin=subprocess.DEVNULL, check=True, **kwargs)

    run("git", "clone", "--local", "--no-hardlinks", "--no-checkout", "--", source, checkout)
    run("git", "-c", "core.autocrlf=false", "checkout", "--detach", PIN, cwd=checkout)
    check_checkout(checkout)
    crate = checkout / "crates/chain-block"
    tests = crate / "tests"
    package = b'name = "chain-block"\nversion = "0.31.18"\ndependencies = [\n'
    code = (HERE / "export.rs").read_bytes()
    for name in ("stream", "observer", "nodes"):
        code += f'\n#[path = "checked_{name}.rs"] mod {name};\n'.encode()
    with (
        add_dependency(crate / "Cargo.toml", b"[dev-dependencies]\n", b'blst = "=0.3.17"\n'),
        add_dependency(checkout / "Cargo.lock", package, b' "blst",\n'),
        install(tests / "checked_schedule.rs", code),
        install(tests / "checked_stream.rs", (HERE / "stream.rs").read_bytes()),
        install(tests / "checked_observer.rs", (HERE / "observer.rs").read_bytes()),
        install(tests / "checked_nodes.rs", (HERE / "nodes.rs").read_bytes()),
    ):
        result = run("cargo", "+1.96.0", "test", "--offline", "--locked", "-j", "2", "-p", "chain-block",
                     "--features", "test-chain", "--test", "checked_schedule", "--no-run",
                     "--message-format=json-render-diagnostics", cwd=checkout, stdout=subprocess.PIPE)
    check_checkout(checkout)
    messages = map(json.loads, result.stdout.splitlines())
    [binary] = [m["executable"] for m in messages if m.get("executable") and m["target"]["name"] == "checked_schedule"]
    return binary


def stream(binary, directory, output, last, interval, changes, nodes=False, *, node_test="nodes::validate"):
    output.mkdir(parents=True, exist_ok=False)
    env = dict(os.environ, STREAM_DIR=str(output), STREAM_INTERVAL_MS=str(interval))
    env.pop("STREAM_LAST_SLOT", None)
    if last is not None:
        env["STREAM_LAST_SLOT"] = str(last)
    for slot, nic in changes:
        (output / f"nic-{slot}.txt").write_text(str(nic), encoding="ascii")
    children = []
    try:
        workers = [("observer::observe", None)]
        if nodes:
            workers.extend((node_test, i) for i in range(6))
        else:
            workers.append(("stream::produce", None))
        for name, index in workers:
            signers = directory / (name.split("::")[0] if index is None else f"node-{index}")
            signers.mkdir()
            process_env = dict(env, CHECKED_SIGNER_DIR=str(signers))
            if index is not None:
                process_env["NODE_INDEX"] = str(index)
            children.append(subprocess.Popen(
                [binary, "--exact", name, "--nocapture"], stdin=subprocess.DEVNULL,
                env=process_env,
            ))
        while any(child.poll() is None for child in children):
            if any(child.returncode not in (None, 0) for child in children):
                raise RuntimeError("Validator stream stopped with an error")
            time.sleep(.2)
        if any(child.returncode for child in children):
            raise RuntimeError("Validator stream failed")
        terminal = json.loads((output / "stopped.json").read_bytes())["lastSlot"]
        if last is not None and last != terminal:
            raise RuntimeError("The stream stopped before its planned end")
        if not (output / f"checked-{terminal}.json").is_file():
            raise RuntimeError("Missing independent validation")
        if nodes:
            for i in range(6):
                if not (output / f"node-{i}-{terminal}.json").is_file():
                    raise RuntimeError(f"Missing terminal block from node {i}")
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
            child.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--last", type=int)
    parser.add_argument("--nodes", action="store_true", help="Six processes, one for each validator after bootstrap")
    parser.add_argument("--interval-ms", type=int, default=8000)
    parser.add_argument("--change", nargs=2, type=int, metavar=("SLOT", "NIC"), action="append", default=[])
    args = parser.parse_args()
    if args.interval_ms < 0 or (args.last is None and args.interval_ms == 0) or (args.last is not None and args.last < 436):
        parser.error("Use a positive interval for an open stream and a final slot of at least 436")
    prior_slot, prior_nic = 436, 31
    for slot, nic in args.change:
        if slot <= prior_slot or (args.last is not None and slot > args.last):
            parser.error("Use ascending update slots from 437 through the final slot")
        if not 1 <= nic <= 40 or nic == prior_nic:
            parser.error("Choose a changed NIC value between 1 and 40")
        prior_slot, prior_nic = slot, nic
    if args.directory.exists():
        parser.error("Choose a new stream directory")
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as scratch:
        root = Path(scratch)
        executable = build(args.validator.resolve(strict=True), root)
        stream(executable, root, args.directory.resolve(), args.last, args.interval_ms, args.change, args.nodes)
