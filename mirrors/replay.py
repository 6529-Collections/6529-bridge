"""Run mirror vectors in the test module of a disposable, clean validator checkout."""

import json
import os
from pathlib import Path
import subprocess
import sys

from .model import TRACE, examples

PIN = "bd0c6069bf03b4440a83034741d14a91654fd318"
HANDLER = Path("crates/chain-exec/src/handlers/r19_bridge/nft.rs")


def replay(checkout):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=checkout, text=True).strip()

    if git("rev-parse", "HEAD") != PIN or git("status", "--porcelain"):
        raise SystemExit(f"Use a clean disposable validator checkout at {PIN}")
    if examples() != json.loads(TRACE.read_text()):
        raise SystemExit("Mirror fixture differs from the model")
    handler = checkout / HANDLER
    original = handler.read_bytes()
    prefix, end, tail = original.rpartition(b"}")
    if not end or tail.strip() or b"mod tests {" not in prefix:
        raise SystemExit("Unexpected validator test module")
    extra = Path(__file__).with_name("validator.rs").read_bytes()
    instrumented = prefix + extra + b"\n}" + tail
    try:
        handler.write_bytes(instrumented)
        result = subprocess.run(
            ["cargo", "+1.96.0", "test", "--locked", "--offline", "-j", "2",
             "-p", "chain-exec", "--lib", "handlers::r19_bridge::nft::tests::mirror_trace::"],
            cwd=checkout, env=dict(os.environ, MIRROR_TRACE=str(TRACE)),
            stdout=subprocess.PIPE, text=True,
        )
        print(result.stdout, end="")
        result.check_returncode()
        if "test result: ok. 2 passed" not in result.stdout:
            raise RuntimeError("Expected both native mirror tests to run")
    finally:
        if handler.read_bytes() != instrumented:
            raise RuntimeError("Concurrent change in scratch checkout, leaving it untouched")
        handler.write_bytes(original)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -B -m mirrors.replay VALIDATOR_CHECKOUT")
    replay(Path(sys.argv[1]).resolve(strict=True))
