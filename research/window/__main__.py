"""Rebuild an offline comparison in a fresh directory outside the repository."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from eth_hash.auto import keccak

from .derive import derive

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
COMPACT = "test/r19/compact/"


def read_files(root, pins):
    files = {}
    for name, digest in pins.items():
        path = root / name
        if not path.resolve(strict=True).is_relative_to(root) or path.is_symlink():
            raise ValueError(f"unexpected input path {name}")
        data = path.read_bytes()
        if path.suffix != ".abi":
            data = data.replace(b"\r\n", b"\n")
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"source SHA-256 differs for {name}")
        files[name] = data
    return files


def inputs(compare):
    pins = json.loads((HERE / "inputs.json").read_bytes())
    files = read_files(ROOT, pins["source"])
    if compare:
        extras = read_files(HERE, pins["comparison"])
        for name, data in extras.items():
            if name.endswith(".sol.in"):
                name = COMPACT + name.removesuffix(".in")
            files[name] = data
        for name, data in derive(files).items():
            files[COMPACT + name] = data
    return files


def prepare(work, files):
    if work.is_relative_to(ROOT):
        raise ValueError("choose a fresh directory outside the checkout")
    work.mkdir(mode=0o700, parents=False, exist_ok=False)
    for name, data in files.items():
        path = work / name
        if not path.resolve().is_relative_to(work):
            raise ValueError(f"unexpected output path {name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)


def check(work, versions):
    pins = json.loads((HERE / "baseline.json").read_bytes())
    for version in versions:
        for name, expected in pins[version].items():
            path = work / "out" / name
            data = json.loads(path.read_bytes())
            actual = [
                keccak(bytes.fromhex(data[key]["object"].removeprefix("0x"))).hex()
                for key in ("bytecode", "deployedBytecode")
            ]
            if actual != expected:
                raise ValueError(f"creation code or runtime template differs for {name}")
        print(version, len(pins[version]), "creation and runtime hash pairs matched", flush=True)


def forge(work, mode, *args):
    subprocess.run(
        ["forge", mode, "--offline", "-j", "2", "--root", str(work),
         "--out", str(work / "out"), "--cache-path", str(work / "cache"), *args],
        cwd=work, stdin=subprocess.DEVNULL, check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="new sibling of the checkout or another unused path")
    parser.add_argument("--v1-only", action="store_true", help="omit the comparator")
    parser.add_argument("--build-only", action="store_true", help="check hashes without running tests")
    args = parser.parse_args()
    if args.work.is_symlink() or args.work.exists():
        parser.error("WORK already exists")
    work = args.work.resolve()
    versions = ("v1",) if args.v1_only else ("v1", "v2")
    prepare(work, inputs(not args.v1_only))
    forge(work, "build")
    check(work, versions)
    if not args.build_only:
        forge(work, "test", "-vv")
        check(work, versions)


if __name__ == "__main__":
    main()
