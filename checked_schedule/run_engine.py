"""Check the recovery history through the local Validator driver and disk store."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from rebuild import HERE
from run_record import EXPECTED, WORK


def replay(validator, commit, source, output, read_port, proofs=False):
    env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", CARGO_NET_OFFLINE="true",
               CARGO_PROFILE_TEST_DEBUG="0", CARGO_INCREMENTAL="0",
               STREAM_DIR=str(source.resolve(strict=True)))
    env.setdefault("CARGO_TARGET_DIR", str(WORK / "engine-target"))
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as scratch:
        root = Path(scratch)
        checkout = root / "client"
        records = root / "records"
        records.mkdir()
        env.update(RECORD_DIR=str(records), ENGINE_STORE=str(root / "store"))

        def run(*args, cwd=checkout):
            subprocess.run(args, env=env, stdin=subprocess.DEVNULL, check=True, cwd=cwd)

        archive = root / "client.tar"
        run("git", "archive", "--format=tar", f"--output={archive}", commit, cwd=validator)
        with tarfile.open(archive) as contents:
            contents.extractall(checkout, filter="data")
        tests = checkout / "crates/chain-node/tests"
        code = (HERE / "engine.rs").read_bytes()
        test = "replay"
        if read_port:
            with (tests / "bridge_engine_port.rs").open("xb") as f:
                f.write((HERE / "engine_port.rs").read_bytes())
            code += b'\n#[path = "bridge_engine_port.rs"] mod port;\n'
            test = "port::via_port"
        if proofs:
            with (tests / "bridge_engine_proof.rs").open("xb") as f:
                f.write((HERE / "engine_proof.rs").read_bytes())
            code += b'\n#[path = "bridge_engine_proof.rs"] mod proof;\n'
            test = "proof::openings"
        with (tests / "bridge_engine.rs").open("xb") as f:
            f.write(code)
        run("cargo", "+1.96.0", "test", "--offline", "--locked", "-j", "2", "-p", "chain-node",
            "--test", "bridge_engine", "--", "--exact", test, "--nocapture")

        for height, expected in EXPECTED.items():
            data = (records / f"{height}.bin").read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest != expected:
                raise ValueError(f"Record changed at height {height}, sha256 {digest}")
            print(f"height {height}, {len(data)} bytes, sha256 {digest}")
        output.parent.mkdir(parents=True, exist_ok=True)
        records.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="Local Validator repository")
    parser.add_argument("commit", help="Exact candidate commit ID")
    parser.add_argument("stream", type=Path, help="Recovery input directory including the prelude")
    parser.add_argument("output", type=Path, help="New directory for the binary records")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--read-port", action="store_true", help="Require the candidate local read command too")
    mode.add_argument("--proofs", action="store_true", help="Check the read command and all 30 state openings")
    args = parser.parse_args()
    if not re.fullmatch("[0-9a-f]{40}", args.commit) or args.output.exists():
        parser.error("Supply a full commit ID and a new output directory")
    replay(args.validator, args.commit, args.stream, args.output.resolve(), args.read_port, args.proofs)
