"""Reproduce the 02b arithmetic proofs offline, without deploying a contract."""

import argparse
import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from struct import pack

from .fixture import registered, sample
from .prepare import HERE, REV, check, prepare

CONSTRAINTS = "42d6c9db2824a591144492ad4300dd0e75dd9fccf514647db9a3059bfe77875c"
PROFILES = {
    "tiny": (
        6,
        "ApplicationGl3Tiny",
        "3d6da90387ad6cf01db980962223cbe0072c8a3c36d02be9cd5a88029edd60ca",
        "d206fde251f978db4ddb517b6e0cd5f832a3a1684800c7e26072adc6cfbdfcf1",
    ),
    "test": (
        10,
        "ApplicationGl3",
        "87e0c0842fc21262da7b01a592cc66afbba333f27a912e4c47bf0cf3c6fc5987",
        "b9737011df8f8585435b1aa19014023e74ad37c6f7459ec3b818f1370d34e951",
    ),
}
OTHER = "32264aaf1a58704d29602f950132755f60eff9ee34015117903395c8e7bebb9a"


def run(app, *args, expect=0):
    result = subprocess.run(
        args, cwd=app, stdin=subprocess.DEVNULL, timeout=600, check=False
    )
    check(
        result.returncode == expect,
        f"{args[0]} returned {result.returncode}, expected {expect}",
    )


def prove(app, out, log_rows, words, digest):
    valid = digest is not None
    (app / "native.bin").write_bytes(pack(">17I", *words))
    binary = (
        app
        / "target/release"
        / ("p3sv-prover.exe" if os.name == "nt" else "p3sv-prover")
    )
    run(app, binary, str(log_rows), out, expect=0 if valid else 2)
    folder = app / out
    record = json.loads((folder / "run.json").read_bytes())
    check(
        record["verified"] is valid and record["public_values"] == words, "Rust result"
    )
    check(
        (
            record["log_trace"],
            record["log_blowup"],
            record["num_queries"],
            record["query_pow_bits"],
        )
        == (log_rows, 8, 21, 20),
        "parameter profile",
    )
    check(
        sha256((folder / "constraints.json").read_bytes()).hexdigest() == CONSTRAINTS,
        "AIR",
    )
    # The upstream rejection mode checks the entire transcript and requires the
    # final arithmetic comparison to fail. A process error is never a passing case.
    mode = [] if valid else ["reject"]
    run(
        app,
        sys.executable,
        "-IB",
        "scripts/p3wire.py",
        *mode,
        out,
        out + "/app",
        out + "/constraints.json",
    )
    metadata = json.loads((folder / "app.meta.json").read_bytes())
    check(
        metadata["public_values"] == words and metadata["field"] == "gl3", "wire inputs"
    )
    literal = (folder / "app.wire.hex").read_text().strip()
    check(literal.startswith("0x"), "wire encoding")
    wire = bytes.fromhex(literal[2:])
    actual = sha256(wire).hexdigest()
    check(not valid or actual == digest, f"{out} proof SHA-256 mismatch")
    print(
        out, "accepted" if valid else "rejected", len(wire), "bytes", actual, flush=True
    )


def generate(app, out, name, digest):
    path = "sol/src/generated/" + name + ".sol"
    run(
        app,
        sys.executable,
        "-IB",
        "scripts/p3wire.py",
        "gen",
        out + "/app.meta.json",
        "sol/template/StarkVerifier.sol.tmpl",
        name,
        path,
        out + "/constraints.json",
        "inline",
    )
    # The archived Solidity was emitted using CRLF. Preserve those exact source
    # bytes even on LF hosts. The two upstream Solidity libraries remain LF.
    source = (app / path).read_text(encoding="utf8").replace("\n", "\r\n").encode()
    check(sha256(source).hexdigest() == digest, f"{name} source mismatch")
    (app / path).write_bytes(source)


def controls(app, words):
    prove(
        app, "checks/other_roster", 6, sample([5, 2, 2, 3, 2, 1], 61, 59, 55, 8), OTHER
    )
    # Four of six equal-weight voters sit exactly at the threshold.
    for i, label in enumerate(["prior", "seen", "timely"]):
        masks = [31, 31, 31, 32]
        masks[i] = 15
        prove(app, "checks/equal_" + label, 6, sample([2] * 6, *masks), None)
    prove(app, "checks/repeated", 6, sample([2] * 6, 63, 31, 31, 1), None)
    prove(app, "checks/premature", 6, words[:15] + [words[16]] * 2, None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "upstream", type=Path, help=f"source archive extracted at {REV}"
    )
    parser.add_argument("app", type=Path, help="fresh directory outside the checkout")
    args = parser.parse_args()
    source, app = args.upstream.resolve(), args.app.resolve()
    check(
        not app.is_relative_to(HERE.parents[1]) and not app.is_relative_to(source),
        "use an external output directory",
    )
    words = registered()
    prepare(source, app)
    os.environ.update(
        CARGO_TARGET_DIR=str(app / "target"),
        CARGO_NET_OFFLINE="true",
        RAYON_NUM_THREADS="2",
    )
    run(
        app,
        "cargo",
        "build",
        "--manifest-path",
        "prover/Cargo.toml",
        "--offline",
        "--locked",
        "--release",
        "-j",
        "2",
    )
    for out, (log_rows, name, digest, sol_digest) in PROFILES.items():
        prove(app, out, log_rows, words, digest)
        generate(app, out, name, sol_digest)
    try:
        controls(app, words)
    finally:
        (app / "native.bin").write_bytes(pack(">17I", *words))
    print("Both verifier sources, three proofs and five arithmetic rejections matched.")


if __name__ == "__main__":
    main()
