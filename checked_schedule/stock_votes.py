"""Export only public BLS votes from an offline synthetic Validator rehearsal.

Build in a new directory. The pinned Validator archive stays separate from
the original checkout. The test program derives synthetic keys in memory.
"""

import argparse
import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path

from checked_schedule import stock_population as stock
from reader.codec import check, parse

NAME = "stock_votes"
SIZES = (6, 32, 128, 512, 1000, 1601, 2000, 4096)
SOURCE = Path(__file__).with_suffix(".rs")
MANIFEST = f"""[package]
name = "{NAME}"
version = "0.0.0"
edition = "2021"
publish = false

[dependencies]
blst = {{ version = "=0.3.17", features = ["portable", "no-threads"] }}
chain-exec = {{ path = "../chain-exec" }}
chain-state = {{ path = "../chain-state", default-features = false }}
chain-tx = {{ path = "../chain-tx" }}
keys = {{ path = "../keys" }}
serde_json = "=1.0.157"
"""
LOCK = f"""
[[package]]
name = "{NAME}"
version = "0.0.0"
dependencies = [
 "blst",
 "chain-exec",
 "chain-state",
 "chain-tx",
 "keys",
 "serde_json",
]
"""
MAIN = """#[allow(dead_code)]
mod metadata;
#[path = "../../chain-exec/tests/common/bls.rs"]
mod real_bls;
fn main() { metadata::run_votes(); }
"""


def prepare(validator, work):
    stock.archive(validator, work)
    client = work / "validator"
    package = client / "crates" / NAME
    (package / "src").mkdir(parents=True)
    (package / "src" / "main.rs").write_bytes(MAIN.encode())
    (package / "src" / "metadata.rs").write_bytes(
        stock.SOURCE.read_bytes() + b'\ninclude!("stock_votes.rs");\n'
    )
    with (client / "Cargo.lock").open("ab") as out:
        out.write(LOCK.encode())


def build(work):
    client = work / "validator"
    (client / "crates" / NAME / "Cargo.toml").write_bytes(MANIFEST.encode())
    (client / "crates" / NAME / "src" / "stock_votes.rs").write_bytes(SOURCE.read_bytes())
    subprocess.run(
        ["cargo", "+1.96.0", "build", "--release", "--locked", "--offline", "-j", "2", "-p", NAME],
        cwd=client,
        env=stock.environment(work),
        stdin=subprocess.DEVNULL,
        check=True,
    )
    return work / "target" / "release" / (NAME + (".exe" if os.name == "nt" else ""))


def export(work, output):
    program = build(work)
    result = subprocess.run(
        [program],
        cwd=work,
        env=stock.environment(work),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        check=True,
    )
    rows = [parse(line) for line in result.stdout.splitlines()]
    check([row["keys"] for row in rows] == list(SIZES), "different roster sizes")
    output.mkdir()
    pins = {}
    for row in rows:
        path = output / (str(row["keys"]) + ".json")
        check(row["synthetic"] is True, "expected synthetic votes")
        data = json.dumps(row, separators=(",", ":"), sort_keys=True).encode() + b"\n"
        path.write_bytes(data)
        pins[path.name] = sha256(data).hexdigest()
        print(row["keys"], len(row["items"]), row["absent"], row["timely"], row["late"], row["minimumVote"])
    info = dict(
        validator=stock.STOCK_VALIDATOR,
        outputs=pins,
        source=sha256(SOURCE.read_bytes()).hexdigest(),
        stock=sha256(stock.SOURCE.read_bytes()).hexdigest(),
        archive=sha256((work / "validator.tar").read_bytes()).hexdigest(),
        executable=sha256(program.read_bytes()).hexdigest(),
    )
    (output / "provenance.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="local clone containing the stock Validator commit")
    parser.add_argument("work", type=Path, help="new offline rehearsal directory")
    args = parser.parse_args()
    work = args.work.resolve()
    prepare(args.validator.resolve(strict=True), work)
    export(work, work / "export")


if __name__ == "__main__":
    main()
