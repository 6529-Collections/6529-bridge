"""Compare the checked schedule history with a pinned validator replay."""

import argparse
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parent / "fixtures/r19"
HISTORY = FIXTURES / "checked-schedule/history.json"
PIN = "bd0c6069bf03b4440a83034741d14a91654fd318"


def check_checkout(checkout):
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=checkout, stdin=subprocess.DEVNULL, text=True,
        ).strip()

    if (Path(git("rev-parse", "--show-toplevel")).resolve() != checkout
            or git("rev-parse", "HEAD") != PIN or git("status", "--porcelain")):
        raise SystemExit(f"Use a clean disposable validator checkout at {PIN}")


@contextmanager
def install(path, data, original=None):
    if original is None:
        with path.open("xb") as f:
            f.write(data)
    else:
        path.write_bytes(data)
    try:
        yield
    finally:
        if path.read_bytes() != data:
            raise RuntimeError(f"Concurrent edit to {path.name}, leaving it untouched")
        if original is None:
            path.unlink()
        else:
            path.write_bytes(original)


@contextmanager
def add_dependency(path, anchor, line):
    original = path.read_bytes()
    if original.count(anchor) != 1:
        raise SystemExit(f"Unexpected layout in {path.name}")
    with install(path, original.replace(anchor, anchor + line), original):
        yield


def capture_consumed():
    output = subprocess.check_output(
        ["forge", "test", "--offline", "-j", "2", "--match-contract", "CheckedNetworkTest",
         "--match-test", "testVotedCallAfterFinalityAndNotice", "--json", "-vvv"],
        cwd=HERE.parent, stdin=subprocess.DEVNULL, text=True,
    )
    [suite] = json.loads(output).values()
    [test] = suite["test_results"].values()
    logs = [log for log in test["logs"] if log["address"] == "0x" + "02" * 20]
    if test["status"] != "Success" or len(logs) != 1:
        raise SystemExit("Expected one Consumed log from the checked NETWORK counter test")
    return json.dumps(logs[0])


def generate(checkout, *, network=False, assets=False, network_log=False):
    check_checkout(checkout)
    captured = capture_consumed() if network_log else None
    crate = checkout / "crates/chain-block"
    tests = crate / "tests"
    # blst is already locked. Only the test crate's dependency list changes.
    package = b'name = "chain-block"\nversion = "0.31.18"\ndependencies = [\n'
    with (
        tempfile.TemporaryDirectory() as tmp,
        ExitStack() as modules,
        add_dependency(crate / "Cargo.toml", b"[dev-dependencies]\n", b'blst = "=0.3.17"\n'),
        add_dependency(checkout / "Cargo.lock", package, b' "blst",\n'),
    ):
        output = Path(tmp).resolve() / "history.json"
        signers = output.parent / "signers"
        signers.mkdir()
        env = dict(os.environ, CHECKED_FFG_OUTPUT=str(output), CHECKED_SIGNER_DIR=str(signers))
        env.pop("CHECKED_NETWORK_LOG", None)
        if captured is not None:
            env["CHECKED_NETWORK_LOG"] = captured
        source = (HERE / "export.rs").read_bytes()
        histories = {}
        for name, enabled in (("network", network or network_log), ("assets", assets)):
            if not enabled:
                continue
            filename = f"checked_{name}.rs"
            modules.enter_context(install(tests / filename, (HERE / f"{name}.rs").read_bytes()))
            source += f'\n#[path = "{filename}"] mod {name};\n'.encode()
            histories[name] = output.parent / f"{name}.json"
            env[f"CHECKED_{name.upper()}_OUTPUT"] = str(histories[name])
        if assets:
            modules.enter_context(install(tests / "asset_escrow.rs", (HERE / "asset_escrow.rs").read_bytes()))
        modules.enter_context(install(tests / "checked_schedule.rs", source))
        subprocess.run(
            ["cargo", "+1.96.0", "test", "--locked", "--offline", "-j", "2",
             "-p", "chain-block", "--test", "checked_schedule", "--features", "test-chain"],
            cwd=checkout, stdin=subprocess.DEVNULL, check=True, env=env,
        )
        for name, path in histories.items():
            if path.read_bytes() != (FIXTURES / f"checked-{name}/history.json").read_bytes():
                raise SystemExit(f"Checked {name} history differs from validator output")
        data = output.read_bytes()
    check_checkout(checkout)
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--network", action="store_true", help="also verify the signed NETWORK history")
    parser.add_argument("--network-log", action="store_true", help="include --network and settle its Foundry log")
    parser.add_argument("--assets", action="store_true", help="also verify the asset history")
    args = parser.parse_args()
    data = generate(
        args.checkout.resolve(strict=True), network=args.network, assets=args.assets, network_log=args.network_log,
    )
    if data != HISTORY.read_bytes():
        raise SystemExit("Checked schedule history differs from validator output")
    print("Checked schedule history reproduced")
    if args.network or args.network_log:
        print("Signed NETWORK history reproduced")
    if args.network_log:
        print("Validator processed the Foundry Consumed log in signed slot 621")
    if args.assets:
        print("Asset history reproduced")
