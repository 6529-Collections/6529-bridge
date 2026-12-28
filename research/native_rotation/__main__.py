"""Build and run the Trial 03 verifier offline, without a prover or a global Cargo cache."""

import argparse
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
import tempfile

from .program import checked, guest, require

HERE = Path(__file__).resolve().parent
ARCHIVE = "b5a60158a1bbd881f43117ffd62b0902be2a51e17eb3000edcae220c322ffb80"
COMMIT = "5693a0f899bf77f02e59c567e88c8ac22302555a"
CRATES = {"isa", "keccak256", "verifier", "zkdsl_compiler"}
DATA = {
    "main.bin": "189a3510c1d055870792139b15988cc3b700ebe60d3db0dbec1965eabd2c686a",
    "public.bin": "9597c4f2ec3c0060a7768be9459c1c2f11fd5675b549c82952ce6f83066ced0a",
    "proof.bin": "519600e14bd509632fe0fa4174d3c5829a9632b8d76305ac29df3291b4f71add",
    "endpoints.abi": "a182370fae691da169f7d1814f965923d699f20a84355f4cb39e319422eaf5e0",
}
FIXTURES = {
    "prefix": "9d8516b367a65c80224607f2db3e73975d0250c3cfac555e827c39c7fcbeb981",
    "prior": "092781b5635004ed888e4889ee41dc32e49f4a53ea0ff8e8c7a8f547984f475f",
    "day1": "9526b756e785fea2d57a46482ccadcdeb05cf72a8b63e0fc682ca622b57b5a28",
    "day2": "e80ad2d53122644eccfbedcd1c612dcc80a63135ebc75564fc9dfbee7dc43565",
    "suffix": "bfae691c68715f353a8c42e6d9212cbf6ad758541dd1c10fedb04da42de75faf",
}


def unpack(path, root):
    """Read only the guest and the four local dependencies from the pinned archive."""
    blob = checked(path.read_bytes(), ARCHIVE, "leanVM archive")
    upstream = None
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as source:
        require(source.pax_headers.get("comment") == COMMIT, "wrong leanVM revision")
        for member in source:
            if not member.isfile():
                continue
            prefix, *parts = PurePosixPath(member.name).parts
            require(prefix == "leanVM-bindings-v0.26.0", "wrong archive root")
            require(".." not in parts and "\\" not in member.name, "unexpected archive path")
            if parts == ["guests", "lean_ethereum.py"]:
                upstream = source.extractfile(member).read()
                continue
            if parts != ["Cargo.toml"] and not (
                len(parts) >= 3 and parts[0] == "crates" and parts[1] in CRATES
            ):
                continue
            target = root.joinpath(*parts)
            require(target.resolve().is_relative_to(root.resolve()), "wrong output path")
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(source.extractfile(member).read())
    require(upstream is not None, "missing upstream guest")
    return upstream


def run(command, cwd, env):
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=300,
    )
    if result.returncode:
        sys.stderr.buffer.write(result.stderr + result.stdout)
        raise ValueError(f"{command[0]} failed ({result.returncode})")
    return result.stdout


def verify(archive, tests):
    inputs = {
        name: checked((HERE / "data" / name).read_bytes(), digest, name)
        for name, digest in DATA.items()
    }
    expected = (HERE / "data/expected.json").read_text(encoding="utf8").encode()
    checked(
        expected,
        "9c96c831b6a8683db218cc8752ae1f2de552d79353c2279b089eb6b210e23728",
        "expected result",
    )
    with tempfile.TemporaryDirectory(prefix="rotation-") as directory:
        work = Path(directory).resolve()
        upstream = unpack(archive, work / "leanvm")
        reader = work / "reader"
        (reader / "src").mkdir(parents=True)
        (reader / "Cargo.toml").write_bytes((HERE / "Cargo.toml.in").read_bytes())
        for name in ("Cargo.lock", "src/main.rs", "src/read.rs", "src/native.rs"):
            (reader / name).write_bytes((HERE / name).read_bytes())
        (reader / "guest.dsl").write_bytes(guest(upstream, inputs.pop("main.bin")))
        for name, payload in inputs.items():
            (reader / name).write_bytes(payload)

        env = dict(os.environ)
        env.update(
            CARGO_HOME=str(work / "cargo"),
            CARGO_NET_OFFLINE="true",
            CARGO_INCREMENTAL="0",
            CARGO_TARGET_DIR=str(work / "target"),
            RUST_TEST_THREADS="1",
        )
        flags = ["--release", "--locked", "--offline", "-j", "2"]
        if tests:
            run(["cargo", "test", *flags], reader, env)
        run(["cargo", "build", *flags], reader, env)
        name = "native_rotation.exe" if os.name == "nt" else "native_rotation"
        output = run([work / "target" / "release" / name], reader, env)
        actual = json.dumps(json.loads(output), indent=2) + "\n"
        require(actual.encode() == expected, "output differs from the historical observations")
        return actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="leanVM bindings-v0.26.0 source tar.gz")
    parser.add_argument("--check", action="store_true", help="also run the Rust controls")
    parser.add_argument("--fixtures", type=Path, help="compare the five original .abi digests")
    args = parser.parse_args()
    if args.fixtures is not None:
        for stem, digest in FIXTURES.items():
            name = f"{stem}-03.abi"
            checked((args.fixtures / name).read_bytes(), digest, name)
    sys.stdout.write(verify(args.archive, args.check))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.TimeoutExpired, tarfile.TarError) as exc:
        sys.exit(f"Trial 03 verification failed: {exc}")
