"""Export three finalized records from the offline six-validator recovery run."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import tomllib

from rebuild import HERE, add_dependency, install
from run_stream import stream

WORK = HERE.parent / "work"
# From the original recovery frames, independent of Record::encode.
# BE64(finalized epoch at slot + 8) || BE64(slot start ms) || root || header || state words.
EXPECTED = {
    12: "21c34c53fb62da3f0c66d6714bcca8db2e20ed71d15332d342a4a1ffe604e3da",
    36: "8e6782d252ca0bd52f9c91e22e439393abdb5c2ddf034d8dde1354cfe371950c",
    46: "2b510586f4ddfecac1eb9b7db8b2e4cfd0e98952850ea11b482d9fa89e3b6d59",
}


def check_nodes(directory, height, data):
    # The first frame is slot 432 at height 8. Finality follows eight slots later.
    slot = 432 + (height - 8) + 8
    ids = set()
    for index in range(6):
        node = json.loads((directory / f"node-{index}-{slot}.json").read_bytes())
        exported = json.loads((directory / f"final-{index}-{height}.json").read_bytes())
        if (node["node"] != index or node["finalizedRoot"] != "0x" + data[16:48].hex()
                or exported != {"keyId": node["keyId"], "record": "0x" + data.hex()}):
            raise ValueError(f"Validator {index} disagrees at height {height}")
        ids.add(node["keyId"])
    if len(ids) != 6:
        raise ValueError("Expected six distinct validators")


def replay(validator, commit, source, output):
    live = source is None
    env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", CARGO_NET_OFFLINE="true",
               CARGO_PROFILE_TEST_DEBUG="0", CARGO_INCREMENTAL="0",
               STREAM_DIR=str(output if live else source.resolve(strict=True)))
    env.setdefault("CARGO_TARGET_DIR", str(WORK / "validator-target"))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        root = Path(scratch)
        checkout = root / "client"
        records = root / "records"
        keys = root / "keys"
        records.mkdir()
        keys.mkdir()
        env.update(RECORD_DIR=str(records), CHECKED_SIGNER_DIR=str(keys))

        def run(*args, cwd=checkout, **kwargs):
            return subprocess.run(args, env=env, stdin=subprocess.DEVNULL, check=True, cwd=cwd, **kwargs)

        # Never install private test modules in the source checkout.
        archive = root / "client.tar"
        run("git", "archive", "--format=tar", f"--output={archive}", commit, cwd=validator)
        with tarfile.open(archive) as contents:
            contents.extractall(checkout, filter="data")
        crate = checkout / "crates/chain-block"
        tests = crate / "tests"
        version = tomllib.loads((crate / "Cargo.toml").read_text(encoding="utf-8"))["package"]["version"]
        package = f'name = "chain-block"\nversion = "{version}"\ndependencies = [\n'.encode()
        code = (HERE / "export.rs").read_bytes()
        for name in ("observer", "stream", "nodes", "record"):
            code += f'\n#[path = "checked_{name}.rs"] mod {name};\n'.encode()
        with (
            add_dependency(crate / "Cargo.toml", b"[dev-dependencies]\n", b'blst = "=0.3.17"\n'),
            add_dependency(checkout / "Cargo.lock", package, b' "blst",\n'),
            install(tests / "checked_schedule.rs", code),
            install(tests / "checked_observer.rs", (HERE / "observer.rs").read_bytes()),
            install(tests / "checked_stream.rs", (HERE / "stream.rs").read_bytes()),
            install(tests / "checked_nodes.rs", (HERE / "nodes.rs").read_bytes()),
            install(tests / "checked_record.rs", (HERE / "record.rs").read_bytes()),
        ):
            built = run("cargo", "+1.96.0", "test", "--offline", "--locked", "-j", "2", "-p", "chain-block",
                        "--features", "test-chain", "--test", "checked_schedule", "--no-run",
                        "--message-format=json-render-diagnostics", stdout=subprocess.PIPE)
        messages = map(json.loads, built.stdout.splitlines())
        [binary] = [m["executable"] for m in messages if m.get("executable") and m["target"]["name"] == "checked_schedule"]
        if live:
            stream(binary, root, output, 478, 0, [(450, 27), (468, 36)], True, node_test="record::validate")

        # In live mode replay the same history in a separate process and
        # compare every local export with the independently derived bytes.
        run(binary, "--exact", "record::recovery_records")

        for height, expected in EXPECTED.items():
            data = (records / f"{height}.bin").read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest != expected:
                raise ValueError(f"Record changed at height {height}, sha256 {digest}")
            if live:
                check_nodes(output, height, data)
            print(f"height {height}, {len(data)} bytes, sha256 {digest}")
        if not live:
            records.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="Local Validator repository with the finalized record API")
    parser.add_argument("commit", help="Exact candidate commit ID")
    parser.add_argument("--live", action="store_true", help="Run all six local validators and the observer")
    parser.add_argument("stream", type=Path, nargs="?", help="Recovery input directory, omit with --live")
    parser.add_argument("output", type=Path, help="New directory for binary records or live stream")
    args = parser.parse_args()
    if args.live != (args.stream is None):
        parser.error("Supply either a recovery input directory or --live")
    if not re.fullmatch("[0-9a-f]{40}", args.commit) or args.output.exists():
        parser.error("Supply a full commit ID and a new output directory")
    replay(args.validator, args.commit, args.stream, args.output.resolve())
