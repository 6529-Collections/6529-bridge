"""Compare deployable module artifacts and build two isolated list-opening meters."""

import json
import re
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.r20_directory.check import read

from . import transform

HERE = Path(__file__).resolve().parent
V38 = {
    256: "8324a4d4fd3cdce3dd9b16f688e45119091f62cba5998a83e0fe8852925edabd",
    1024: "714af3e40398d571eb463bd7fcfb29a9ad26dcd1ac28ed750ade1e05ae69ab83",
}
SOURCES = "9b4400f10370fbfc8e694a2e43337df852bc743b1a44fed414044df932957fd5"


def budget(work):
    check(shutil.disk_usage(work).free > 16 * 2**30, "free space")
    check(
        sum(p.stat().st_size for p in work.rglob("*") if p.is_file()) < 100 * 2**20,
        "work size",
    )


def layout(artifact):
    # Type names in storageLayout include source-order-dependent AST numbers.
    text = json.dumps(artifact["storageLayout"], sort_keys=True)
    text = re.sub(r'"astId": [0-9]+, ', "", text)
    return re.sub(r'(?<=\))[0-9]+(?=_(?:storage|memory|calldata)|")', "", text)


def obj(a, kind="bytecode"):
    return bytes.fromhex(a[kind]["object"].removeprefix("0x"))


def compile_at(root, sources, fold, *, meter=False):
    root.mkdir()
    for name, raw in sources.items():
        if meter and name not in (
            "foundry.toml",
            "test/r19/CheckpointBls.sol",
            "test/r19/native/R20Roster.sol",
        ):
            continue
        dst = root / name
        dst.parent.mkdir(exist_ok=True, parents=True)
        if fold and name.endswith("/R20Roster.sol"):
            raw = transform.roster(raw.decode()).encode()
        dst.write_bytes(raw)
    if meter:
        (root / "test/Meter.sol").write_bytes(
            (HERE / "Meter.sol.inc").read_bytes().replace(b"\r\n", b"\n")
        )
    subprocess.run(
        ["forge", "build", "--offline", "-j", "1", "--quiet"],
        cwd=root,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    return root / "work/foundry-out"


def artifact(out, name):
    (path,) = out.glob("*/" + name + ".json")
    return json.loads(path.read_bytes())


def compile_both(base, work):
    for n, pin in V38.items():
        build = json.loads(read(base / f"c{n}/build.json", pin))
        check(build["seats"] == n and build["version"] == 38, "version")
    lab = base / "c1024/lab"
    src = {
        p.relative_to(lab).as_posix(): p.read_bytes().replace(b"\r\n", b"\n")
        for p in lab.rglob("*")
        if p.is_file() and p.suffix in (".toml", ".sol")
    }
    digests = {k: sha256(v).hexdigest() for k, v in src.items()}
    check(
        sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest() == SOURCES,
        "V38 sources",
    )
    outputs = []
    for tag in ("v38", "fold"):
        budget(work)
        outputs.append(compile_at(work / tag, src, tag == "fold"))
    sizes = {}
    for name, pinned in build["sizes"].items():
        a, b = (artifact(out, name) for out in outputs)
        check(a["abi"] == b["abi"] and layout(a) == layout(b), name + " ABI or layout")
        for key, label in [("bytecode", "creation"), ("deployedBytecode", "runtime")]:
            check(keccak(obj(a, key)).hex() == pinned[label], name + " pin")
            check(
                (obj(a, key) == obj(b, key)) == (name != "Tables"), name + " bytecode"
            )
        sizes[name] = [len(obj(k, "deployedBytecode")) for k in (a, b)]
        check(max(sizes[name]) <= 10100, "runtime limit")
        if name == "Tables":
            hashes = [keccak(obj(k, "deployedBytecode")).hex() for k in (a, b)]
    meters = []
    for i, tag in enumerate(("baseMeter", "foldMeter")):
        budget(work)
        meters.append(
            artifact(compile_at(work / tag, src, bool(i), meter=True), "Meter")
        )
    for m in meters:
        check(
            next(
                x["slot"]
                for x in m["storageLayout"]["storage"]
                if x["label"] == "rosters"
            )
            == "2",
            "meter layout",
        )
    report = {"runtimeBytes": sizes, "tablesKeccak": hashes}
    (work / "modules.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    return [obj(m) for m in meters], report
