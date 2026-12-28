"""Run the validator test in a clean, disposable checkout and compare its output."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile

PIN = "bd0c6069bf03b4440a83034741d14a91654fd318"
HERE = Path(__file__).resolve().parent
FIXTURE = HERE.parent / "fixtures/r19/outbox/vectors.json"


def generate(checkout):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=checkout).strip()

    if git("rev-parse", "HEAD") != PIN.encode() or git("status", "--porcelain"):
        raise SystemExit(f"Use a clean scratch validator checkout at {PIN}")
    src = checkout / "crates/chain-exec/src"
    lib = src / "lib.rs"
    module = src / "r19_outbox_vectors.rs"
    original = lib.read_bytes()
    seed = (HERE / "bridge_seed.rs").read_bytes()
    vectors = (HERE / "vectors.rs").read_bytes()
    patched = (original + b"\n#[cfg(test)]\nmod bridge_seed {\n" + seed
               + b"\n}\n#[cfg(test)]\nmod r19_outbox_vectors;\n")
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "vectors.json"
        with module.open("xb") as f:
            f.write(vectors)
        try:
            lib.write_bytes(patched)
            subprocess.run(
                ["cargo", "+1.96.0", "test", "--offline", "--locked", "-j", "2",
                 "-p", "chain-exec", "--lib", "r19_outbox_vectors::export", "--", "--exact"],
                cwd=checkout, env=dict(os.environ, R19_OUTBOX_FILE=str(dest)),
                stdin=subprocess.DEVNULL, check=True,
            )
            return dest.read_bytes()
        finally:
            if lib.read_bytes() == patched:
                lib.write_bytes(original)
            if module.read_bytes() == vectors:
                module.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    generated = generate(args.checkout.resolve())
    if args.write:
        FIXTURE.write_bytes(generated)
    elif generated != FIXTURE.read_bytes().replace(b"\r\n", b"\n"):
        raise SystemExit("Outbox fixture differs from validator output")
    print("Validator outbox vectors reproduced")
