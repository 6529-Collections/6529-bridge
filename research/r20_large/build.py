"""Generate separately pinned V29 kernels in a fresh isolated scratch directory."""

import argparse
import json
import os
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

import rlp
from eth_hash.auto import keccak

from reader.codec import check, parse
from research.long_link.build import replace
from research.r20_fast64.build import portion
from research.r20_large_input import source
from research.r20_large_roster import transform as roster
from research.r20_small64 import build as pages
from research.r20_wide import build as wide

from . import flow, masks

HERE = Path(__file__).resolve().parent
ROOT = wide.ROOT
MODULES = (*pages.MODULES, "Registry", "Resume", "Route")
NAME = wide.NAME
ADDRESS = {
    name: 'address(bytes20(hex"'
    + keccak(rlp.encode([pages.DEPLOYER, i]))[-20:].hex()
    + '"))'
    for i, name in enumerate((*MODULES, NAME))
}


def dependencies():
    for name, pin in parse((HERE / "inputs.json").read_bytes()).items():
        raw = (ROOT / "research" / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(raw).hexdigest() == pin, "dependency changed " + name)


def verify(work, n):
    dependencies()
    out = work / "lab/work/foundry-out"
    raw = (work / "build.json").read_bytes()
    check(
        sha256(raw).hexdigest() == parse((HERE / "compiled.json").read_bytes())[str(n)],
        "module pins",
    )
    spec = parse(raw)
    check(
        spec["seats"] == n
        and spec["bootstrap"] == source.pins(n)["bootstrap"]
        and spec["sizes"] == fingerprint(out, (*MODULES, NAME)),
        "compiled modules",
    )

    def normalized(value):
        if isinstance(value, list):
            return [normalized(x) for x in value]
        if isinstance(value, dict):
            return {k: normalized(v) for k, v in value.items() if k != "contract"}
        return value

    layout = normalized(artifact(out, NAME, NAME)["storageLayout"])
    for k in ("Registry", "Resume", "Route", "Tables", "Sign", "Window", "Checks"):
        check(
            normalized(artifact(out, k, k)["storageLayout"]) == layout,
            "module layout " + k,
        )
    return spec


def reserve(dir):
    wide.v25.reserve(ROOT)
    check(shutil.disk_usage(dir).free > 10 * 2**30, "scratch free space")
    check(
        sum(x.stat().st_size for x in dir.rglob("*") if x.is_file()) < 500 * 2**20,
        "scratch bound",
    )


def fresh(work, dependencies):
    check(
        not any(work.is_relative_to(dep.resolve()) for dep in (ROOT, *dependencies)),
        "outside input tree",
    )
    work.mkdir()
    tmp = work / "temp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp))
    reserve(work)


def artpath(out, k):
    if k in MODULES[10:]:
        return out / "R20Medium.sol" / (k + ".json")
    return pages.artpath(out, k)


def artifact(out, src, name):
    check(src == name, "unexpected artifact path")
    return parse(artpath(out, name).read_bytes())


def fingerprint(out, names):
    items = {}
    for k in names:
        obj = artifact(out, k, k)
        init, body = [
            bytes.fromhex(obj[part]["object"][2:])
            for part in ("bytecode", "deployedBytecode")
        ]
        check(
            not obj["deployedBytecode"].get("immutableReferences")
            and 0 < len(init) < 46000
            and 0 < len(body) <= 24576,
            "size or immutables",
        )
        items[k] = {
            "creation": keccak(init).hex(),
            "runtime": keccak(body).hex(),
            "sizes": [len(init), len(body)],
        }
    return items


def compile_lab(path):
    subprocess.run(
        ["forge", "build", pages.C, "--root", str(path), "--offline", "-j", "1"],
        cwd=path,
        check=True,
        stdin=subprocess.DEVNULL,
    )


def generate(s, bootstrap):
    check(
        ADDRESS["Registry"] == roster.REGISTRY and ADDRESS[NAME] != roster.REGISTRY,
        "module order",
    )
    s = replace(
        s,
        "address internal constant HOST = " + roster.REGISTRY,
        "address internal constant HOST = " + ADDRESS[NAME],
    )
    s = replace(s, "            28\n", "            29\n")
    if bootstrap != wide.profile(256):
        s = replace(s, wide.profile(256), bootstrap)
    s = roster.kernel(s)
    s = masks.kernel(s)
    s = flow.kernel(s, ADDRESS)
    declaration = f"bytes32[{len(MODULES)}] memory pins;\n"
    for i, k in enumerate(MODULES):
        declaration += f"        pins[{i}] = {ADDRESS[k]}.codehash;\n"
    return portion(
        s, "bytes32[10] memory pins;", "        if (address(this)!=HOST", declaration
    )


def build(template, work, n):
    dependencies()
    initial = wide.verify(template, 256)
    check(initial["packed"], "packed source required")
    bootstrap = source.pins(n)["bootstrap"]
    check(len(bytes.fromhex(bootstrap)) == 32, "bootstrap length")
    fresh(work, [template])
    path = work / "lab"
    for name, pin in parse((HERE / "template.json").read_bytes()).items():
        s = (template / "lab" / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(s).hexdigest() == pin, "source changed " + name)
        s = s.decode()
        if name == pages.C:
            host = generate(s, bootstrap)
            continue
        transform = {
            pages.N + "R20Roster.sol": lambda x: masks.roster(roster.roster(x)),
            pages.N + "R20Evidence.sol": masks.evidence,
            pages.P: roster.permit,
            "test/r19/compact/R20Proofs.sol": masks.proofs,
        }.get(name)
        wide.v25.put(path, name, s if transform is None else transform(s))
    marker = "contract R20Medium is Format"
    check(host.count(marker) == 1, "controller marker")
    wide.v25.put(path, pages.C, host.split(marker)[0])
    compile_lab(path)
    out = path / "work/foundry-out"
    modules = fingerprint(out, MODULES)
    key = keccak(b"".join(bytes.fromhex(modules[k]["runtime"]) for k in MODULES)).hex()
    print("MODULES", key, [(k, v["sizes"][1]) for k, v in modules.items()], flush=True)
    host = replace(host, initial["modules"], key)
    host = replace(
        host, initial["sizes"]["R20Proofs"]["runtime"], modules["R20Proofs"]["runtime"]
    )
    wide.v25.put(path, pages.C, host)
    compile_lab(path)
    sizes = fingerprint(out, (*MODULES, NAME))
    check(all(sizes[k] == modules[k] for k in MODULES), "modules changed")
    data = {"seats": n, "bootstrap": bootstrap, "modules": key, "sizes": sizes}
    raw = (json.dumps(data, indent=2) + "\n").encode()
    (work / "build.json").write_bytes(raw)
    verify(work, n)
    print("BUILD", sha256(raw).hexdigest(), sizes[NAME], flush=True)
    reserve(work)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("template", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("seats", type=int, choices=(256, 1024))
    args = cli.parse_args()
    build(args.template.resolve(), args.work.resolve(), args.seats)
