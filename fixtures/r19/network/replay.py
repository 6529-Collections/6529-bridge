"""Replay against a clean disposable validator checkout. No network access needed."""

import argparse
import json
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
BRIDGE = HERE.parents[2]
PIN = "bd0c6069bf03b4440a83034741d14a91654fd318"


def command(args, cwd=BRIDGE, **kwargs):
    return subprocess.check_output(args, cwd=cwd, text=True, stdin=subprocess.DEVNULL, **kwargs)


def run_validator(validator, runtime, logs):
    out = command(
        ["cargo", "+1.96.0", "test", "--locked", "--offline", "-j", "2", "-p", "chain-exec",
         "--lib", "bridge_network::export_network_trace", "--", "--nocapture"],
        validator,
        env=dict(os.environ, NETWORK_COUNTER_RUNTIME=runtime, NETWORK_LOGS=json.dumps(logs)),
    )
    [trace] = [line.removeprefix("NETWORK_TRACE ") for line in out.splitlines() if line.startswith("NETWORK_TRACE ")]
    return json.loads(trace)


def capture():
    output = command([
        "forge", "test", "--offline", "-j", "2", "--match-contract", "NetworkAccountTest",
        "--match-test", "testNetworkCounterVoidAndPayment", "--json", "-vvv",
    ])
    [suite] = json.loads(output).values()
    [test] = suite["test_results"].values()
    logs = [log for log in test["logs"] if log["address"] == "0x" + "02" * 20]
    if test["status"] != "Success" or len(logs) != 3:
        raise SystemExit("Expected three Consumed logs from the open register")
    return logs


def replay(validator, write):
    if command(["git", "rev-parse", "HEAD"], validator).strip() != PIN or command(
        ["git", "status", "--porcelain"], validator
    ):
        raise SystemExit(f"Expected a clean disposable checkout at {PIN}")
    command(["forge", "build", "--offline", "-j", "2", "test/r19/NetworkCounter.sol"])
    artifact = BRIDGE / "work/foundry-out/NetworkCounter.sol/NetworkCounter.json"
    runtime = json.loads(artifact.read_text())["deployedBytecode"]["object"]
    source = validator / "crates/chain-exec/src/handlers/network/operations.rs"
    original = source.read_bytes()
    anchor = b"mod paid_dispatch {"
    if original.count(anchor) != 1:
        raise SystemExit("Missing paid_dispatch test module")
    injected = original.replace(anchor, anchor + b"\n" + (HERE / "export.rs").read_bytes())
    fixture = HERE / "trace.json"
    try:
        source.write_bytes(injected)
        if write:
            candidate = run_validator(validator, runtime, [])
            fixture.write_text(json.dumps(candidate, indent=2) + "\n", encoding="utf-8", newline="\n")
        result = run_validator(validator, runtime, capture())
        if result != json.loads(fixture.read_text()):
            raise SystemExit("Trace mismatch")
        print("Verified NETWORK", result["outboxRoot"], result["consumed"]["handled"])
    finally:
        if source.read_bytes() == injected:
            source.write_bytes(original)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path)
    parser.add_argument("--write", action="store_true", help="regenerate trace.json before replay")
    args = parser.parse_args()
    replay(args.validator.resolve(), args.write)
