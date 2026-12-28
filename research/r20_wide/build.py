"""Build isolated V28 kernels against an independently pinned native profile."""

import argparse
import json
import os
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20_fast64.build import dependencies as base
from research.r20_fast64.build import replace, v25
from research.r20_small64 import build as pages
from research.r20_turn64 import source as original

from . import packed
from .transform import kernel, permit, proofs, roster

HERE = Path(__file__).resolve().parent
ROOT = v25.ROOT
MODULES = pages.MODULES
NAME = v25.NAME


def reserve(destination):
    v25.reserve(destination)
    check(
        sum(x.stat().st_size for x in destination.rglob("*") if x.is_file())
        < 225 * 2**20,
        "scratch bound",
    )


def dependencies():
    base()
    for name, expected in parse((HERE / "inputs.json").read_bytes()).items():
        data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == expected, "changed input " + name)


def profile(n):
    check(n in (64, 256), "unsupported seats")
    return (
        original.pins()["bootstrap"]
        if n == 64
        else parse((HERE / "origin.json").read_bytes())["bootstrap"]
    )


def fingerprint(out, names):
    result = {}
    for k in names:
        artifact = parse(pages.artpath(out, k).read_bytes())
        init, code = [
            bytes.fromhex(artifact[a]["object"][2:])
            for a in ("bytecode", "deployedBytecode")
        ]
        check(
            not artifact["deployedBytecode"].get("immutableReferences")
            and 0 < len(init) < 46000
            and 0 < len(code) <= 24576,
            "module size or immutables",
        )
        result[k] = {
            "creation": keccak(init).hex(),
            "runtime": keccak(code).hex(),
            "sizes": [len(init), len(code)],
        }
    return result


def layout(out):
    """All four delegate modules must use the same storage type graph."""

    def normalized(value):
        if isinstance(value, dict):
            return {key: normalized(v) for key, v in value.items() if key != "contract"}
        if isinstance(value, list):
            return [normalized(v) for v in value]
        return value

    def schema(name):
        return normalized(parse(pages.artpath(out, name).read_bytes())["storageLayout"])

    controller = schema(NAME)
    for key in ("Tables", "Checks", "Window", "Sign"):
        check(schema(key) == controller, "storage layout " + key)


def verify(build, n):
    out = build / "lab/work/foundry-out"
    raw = (build / "build.json").read_bytes()
    spec = parse(raw)
    key = str(n) + ("-packed" if spec.get("packed") else "-storage")
    expected = parse((HERE / "compiled.json").read_bytes())[key]
    check(
        sha256(raw).hexdigest() == expected
        and spec["seats"] == n
        and spec["bootstrap"] == profile(n)
        and spec["sizes"] == fingerprint(out, (*MODULES, NAME)),
        "compiled pins",
    )
    layout(out)
    return spec


def build(template, work, n, *, records=False):
    dependencies()
    work = work.resolve()
    check(
        not work.is_relative_to(ROOT) and not work.is_relative_to(template.resolve()),
        "outside sources",
    )
    v25.reserve(work.parent)
    work.mkdir()
    tmp = work / "temp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp))
    expected = profile(n)
    pin = bytes.fromhex(expected)
    check(len(pin) == 32 and any(pin), "bootstrap width")
    target = work / "lab"
    src = parse((pages.HERE / "pins.json").read_bytes())
    for name, digest in src.items():
        s = pages.load(template / name, digest).decode().replace("\r\n", "\n")
        if name == pages.C:
            host = s if n == 64 else replace(s, original.pins()["bootstrap"], expected)
            continue
        change = {
            pages.N + "R20Roster.sol": roster,
            pages.N + "R20Evidence.sol": pages.evidence,
            pages.N + "R20Body.sol": pages.body,
            pages.P: permit,
            "test/r19/compact/R20Proofs.sol": proofs,
        }.get(name)
        generated = change(s) if change else s
        if records and change is roster:
            generated = packed.roster(generated)
        v25.put(target, name, generated)
    # The first pass emits only modules. No unpinned controller is built.
    marker = "contract R20Medium is Format"

    def compile_host(key):
        value = kernel(host, key)
        return packed.kernel(value) if records else value

    partial = compile_host("00" * 32)
    check(partial.count(marker) == 1, "controller shape")
    v25.put(target, pages.C, partial.split(marker)[0])
    v25.forge(target, "build", pages.C)
    out = target / "work/foundry-out"
    modules = fingerprint(out, MODULES)
    key = keccak(b"".join(bytes.fromhex(modules[m]["runtime"]) for m in MODULES)).hex()
    # The controller separately binds the helper as well as the entire bundle.
    host = replace(
        host,
        "address(helper).codehash != 0xd34549a8c59e79437276f91d60cf18c21a2365f646e756511082a85197c6c39a",
        "address(helper).codehash != 0x" + modules["R20Proofs"]["runtime"],
    )
    v25.put(target, pages.C, compile_host(key))
    v25.forge(target, "build", pages.C)
    sizes = fingerprint(out, (*MODULES, NAME))
    check(all(sizes[k] == modules[k] for k in MODULES), "different code after binding")
    data = {"seats": n, "bootstrap": expected, "modules": key, "sizes": sizes}
    if records:
        data["packed"] = True
    (work / "build.json").write_bytes((json.dumps(data, indent=2) + "\n").encode())
    verify(work, n)
    print("sealed build", n, key, sizes[NAME], flush=True)
    reserve(work)
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("template", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("n", type=int, choices=(64, 256))
    cli.add_argument("--packed", action="store_true")
    args = cli.parse_args()
    build(args.template, args.work, args.n, records=args.packed)
