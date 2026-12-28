"""Compare the pinned validator's test output with the committed history."""

import argparse
from contextlib import contextmanager, ExitStack
import os
from pathlib import Path
import subprocess
import tempfile

BASE = Path(__file__).resolve().parents[1]
HISTORY = BASE / "fixtures/r19/finality/history.json"
PIN = "bd0c6069bf03b4440a83034741d14a91654fd318"


@contextmanager
def add_module(path, source):
    with path.open("xb") as out:
        out.write(source)
    try:
        yield
    finally:
        if path.read_bytes() == source:
            path.unlink()


def generate(checkout):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=checkout, stdin=subprocess.DEVNULL).strip()

    if git("rev-parse", "HEAD") != PIN.encode() or git("status", "--porcelain"):
        raise SystemExit(f"Use a clean, disposable validator checkout at {PIN}")

    crate = checkout / "crates/chain-exec"
    lib = crate / "src/lib.rs"
    original = lib.read_bytes()
    patched = original + b'\n#[cfg(feature = "test-clock")]\npub mod bridge_seed;\n'
    modules = {
        "src/bridge_seed.rs": "outbox/bridge_seed.rs",
        "tests/r19_identity_state.rs": "identity/r19/state.rs",
        "tests/bridge_ffg.rs": "finality/export.rs",
    }
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
        dest = Path(tmp) / "history.json"
        for target, source in modules.items():
            stack.enter_context(add_module(crate / target, (BASE / source).read_bytes()))
        # Reuse the outbox writer at the complete cumulative list length.
        source = (BASE / "outbox/vectors.rs").read_text(encoding="utf-8")
        def helper(name):
            start = source.index(f"fn {name}(")
            end = source.index("\n}", start) + 2
            return source[start:end]

        opening = "\n".join(map(helper, ("proof", "event", "consume"))).encode("utf-8")
        stack.enter_context(add_module(crate / "tests/common/r19_opening.rs", opening))
        try:
            lib.write_bytes(patched)
            subprocess.run(
                ["cargo", "+1.96.0", "test", "--locked", "--offline", "-j", "2",
                 "-p", "chain-exec", "--test", "bridge_ffg"],
                cwd=checkout, env=dict(os.environ, FFG_OUTPUT=str(dest)),
                stdin=subprocess.DEVNULL, check=True,
            )
            return dest.read_bytes(), dest.with_name("assets.json").read_bytes()
        finally:
            if lib.read_bytes() == patched:
                lib.write_bytes(original)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    history, assets = generate(args.checkout.resolve())
    if history != HISTORY.read_bytes().replace(b"\r\n", b"\n"):
        raise SystemExit("Finality history differs from validator output")
    if assets != HISTORY.with_name("assets.json").read_bytes().replace(b"\r\n", b"\n"):
        raise SystemExit("Asset proofs differ from validator output")
    print("Reproduced the complete validator history and asset proofs")
