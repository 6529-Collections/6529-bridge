"""Regenerate the Wave vector with a test in a clean scratch validator checkout."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
PIN = "bd0c6069bf03b4440a83034741d14a91654fd318"


def generate(checkout):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=checkout).strip()

    if git("rev-parse", "HEAD") != PIN.encode() or git("status", "--porcelain"):
        raise SystemExit(f"Use a clean scratch validator checkout at {PIN}")
    test = checkout / "crates/chain-exec/tests/r19_wave_result.rs"
    source = (HERE / "generate.rs").read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "wave.json"
        with test.open("xb") as f:
            f.write(source)
        try:
            subprocess.run(
                ["cargo", "+1.96.0", "test", "--offline", "--locked", "-j", "2",
                 "-p", "chain-exec", "--test", "r19_wave_result"],
                cwd=checkout, env=dict(os.environ, R19_WAVE_FILE=str(output)),
                stdin=subprocess.DEVNULL, check=True,
            )
            return output.read_bytes()
        finally:
            if test.read_bytes() == source:
                test.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    vector = HERE / "wave.json"
    data = generate(args.checkout.resolve())
    if args.write:
        vector.write_bytes(data)
    elif data != vector.read_bytes().replace(b"\r\n", b"\n"):
        raise SystemExit("Wave result differs from validator output")
    print("Wave result reproduced")
