"""Use a temporary Cargo project to check the detached record proofs."""

import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
BASE = "bd0c6069bf03b4440a83034741d14a91654fd318"


def generate(checkout):
    paths = ["Cargo.toml", "Cargo.lock", "crates/chain-state", "crates/chain-tx"]
    subprocess.run(["git", "diff", "--no-ext-diff", "--quiet", BASE, "--", *paths],
                   cwd=checkout, stdin=subprocess.DEVNULL, check=True)
    with TemporaryDirectory(prefix="state-records-") as temp:
        project = Path(temp)
        dependencies = ""
        for name in ("chain-state", "chain-tx"):
            path = json.dumps((checkout / "crates" / name).as_posix())
            dependencies += f"{name} = {{ path = {path}, default-features = false }}\n"
        (project / "Cargo.toml").write_text(
            '[package]\nname = "state-records"\nversion = "0.0.0"\nedition = "2021"\n'
            '[dependencies]\nserde_json = "=1.0.157"\n' + dependencies, encoding="utf-8")
        (project / "src").mkdir()
        (project / "Cargo.lock").write_bytes((checkout / "Cargo.lock").read_bytes())
        (project / "src/main.rs").write_bytes((HERE / "records.rs").read_bytes())
        vectors = checkout / "crates/chain-tx/vectors/spec"
        return subprocess.check_output(
            ["cargo", "+1.96.0", "run", "--offline", "--quiet", "-j", "2", "--", str(vectors)],
            cwd=project, env=dict(os.environ, CARGO_TARGET_DIR=str(project / "target")),
            stdin=subprocess.DEVNULL,
        ).replace(b"\r\n", b"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data = generate(args.checkout.resolve())
    target = HERE / "records.json"
    if args.write:
        target.write_bytes(data)
    elif target.read_bytes().replace(b"\r\n", b"\n") != data:
        raise SystemExit("Detached state proofs differ from the Validator codec")
    print("Detached state proof vectors reproduced")
