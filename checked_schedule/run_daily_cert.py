"""Build the six-signer devnet certificate reader from an isolated Validator archive."""

import argparse
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

CANDIDATE = "045fea33c8c455dc7f04073fa50e690288466fa9"
COMBINED = "4a1921b44b1923706c4a0ebec6cb48c298b2751a"


def build(validator, output, combined=False):
    output = output.resolve()
    output.mkdir(exist_ok=True, parents=True)
    target = output / "target"
    env = dict(os.environ, GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", CARGO_NET_OFFLINE="true",
               CARGO_PROFILE_DEV_DEBUG="0", CARGO_INCREMENTAL="0", CARGO_TARGET_DIR=str(target))
    with tempfile.TemporaryDirectory(dir=output) as scratch:
        root = Path(scratch)
        archive, client = root / "validator.tar", root / "client"
        subprocess.run(["git", "archive", "--format=tar", f"--output={archive}", COMBINED if combined else CANDIDATE],
                       cwd=validator, env=env, stdin=subprocess.DEVNULL, check=True)
        with tarfile.open(archive) as files:
            files.extractall(client, filter="data")
        examples = client / "crates/protocol/examples"
        examples.mkdir(exist_ok=True)
        with (examples / "daily_cert.rs").open("xb") as f:
            f.write(Path(__file__).with_name("daily_cert.rs").read_bytes())
        subprocess.run(["cargo", "+1.96.0", "build", "--locked", "--offline", "-j", "2",
                        "-p", "protocol", "--example", "daily_cert"],
                       cwd=client, env=env, stdin=subprocess.DEVNULL, check=True)
    print(target / "debug/examples" / ("daily_cert.exe" if os.name == "nt" else "daily_cert"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="Local repository with the candidate commit")
    parser.add_argument("output", type=Path, help="Private output directory for this build")
    parser.add_argument("--combined", action="store_true", help="Build with the combined client candidate")
    args = parser.parse_args()
    build(args.validator, args.output, args.combined)
