"""Compare the two-day roster cache against WindowLink in a fresh offline build."""
import argparse
from hashlib import sha256
import json
import lzma
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from research.window import __main__ as window
from tools.r19.compact import LINK, PACKAGE
from .derive import derive

HERE = Path(__file__).resolve().parent
STEPS = [LINK + "[]"]


def packages(digest):
    raw = (HERE / "histories.xz").read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("compressed evidence differs")
    nic, live, tails = decode(["bytes", "bytes", "bytes[4]"], lzma.decompress(raw))
    start, anchor, proof = decode(PACKAGE, nic)
    (links,) = decode(STEPS, proof)
    if len(links) != 17:
        raise ValueError("handover count")
    result = {"fixtures/proofnic.abi": nic, "fixtures/prooflive.abi": live}
    for i, suffix in enumerate(tails, 1):
        (extra,) = decode(STEPS, suffix)
        if len(extra) != 8:
            raise ValueError("early epoch count")
        series = encode(STEPS, [links[:i] + extra])
        result[f"fixtures/first{i}.abi"] = encode(PACKAGE, [start, anchor, series])
    for i in (0, 1, 2, 16):
        result[f"fixtures/link{i}.abi"] = encode(STEPS, [[links[i]]])
    return result


def inputs(pins):
    files = window.inputs(True)
    generated = derive(files)
    generated.update(packages(pins["evidence"]))
    for name, data in window.read_files(HERE, pins["tests"]).items():
        generated[window.COMPACT + name.removesuffix(".in")] = data
    hashes = {key: sha256(data).hexdigest() for key, data in generated.items()}
    if hashes != pins["generated"] or generated.keys() & files.keys():
        raise ValueError("unexpected source or evidence in the comparison")
    return files | generated


def check(work, pins):
    window.check(work, ("v1", "v2"))
    for name, hashes in pins["contracts"].items():
        doc = json.loads((work / "out" / name).read_bytes())
        actual = [
            keccak(bytes.fromhex(doc[k]["object"].removeprefix("0x"))).hex()
            for k in ("bytecode", "deployedBytecode")
        ]
        if actual != hashes:
            raise ValueError(f"creation or runtime hash differs for {name}")
    print("cache", len(pins["contracts"]), "creation and runtime hash pairs matched", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="unused directory outside the checkout")
    parser.add_argument("--build-only", action="store_true", help="check hashes without running tests")
    args = parser.parse_args()
    if args.work.exists() or args.work.is_symlink():
        parser.error("WORK already exists")
    work = args.work.resolve()
    pins = json.loads((HERE / "pins.json").read_bytes())
    window.prepare(work, inputs(pins))
    window.forge(work, "build")
    check(work, pins)
    if not args.build_only:
        window.forge(work, "test", "-vv")
        check(work, pins)


if __name__ == "__main__":
    main()
