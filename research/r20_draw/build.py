"""Offline build restricted to the checked account-binding dependencies."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage

from eth_hash.auto import keccak

from reader.codec import check

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def verify_sources():
    for path, digest in json.loads((HERE / "sources.json").read_bytes()).items():
        check(
            sha256((ROOT / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            == digest,
            "different dependency " + path,
        )


def compile_trial(work):
    verify_sources()
    check(
        not work.exists() and not work.is_relative_to(ROOT),
        "choose a fresh external directory",
    )
    check(disk_usage(work.parent).free > 19 * 2**30, "insufficient reserve")
    work.mkdir()
    for name in [
        "foundry.toml",
        "research/r20_draw/EpochDraw.sol",
        "research/r20_draw/EpochDraw.t.sol",
        *(
            k
            for k in json.loads((HERE / "sources.json").read_bytes())
            if k.startswith("research/") and k.endswith(".sol")
        ),
    ]:
        content = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        path = work / name.replace("research/", "test/")
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(content)
    subprocess.run(
        ["forge", "test", "--root", str(work), "--offline", "-j", "2"],
        cwd=work,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    return work / "work/foundry-out"


def pair(out, name):
    a = json.loads((out / (name + ".sol") / (name + ".json")).read_bytes())
    parts = [
        bytes.fromhex(a[k]["object"].removeprefix("0x"))
        for k in ("bytecode", "deployedBytecode")
    ]
    return {"size": [len(p) for p in parts], "digest": [keccak(p).hex() for p in parts]}


def build(work):
    out = compile_trial(work)
    previous = json.loads((HERE.parent / "r20_account_cost/build.json").read_bytes())
    for k in ("AccountBinding", "R20Weights", "Projection", "PairProjection"):
        check(pair(out, k) == previous[k], "different predecessor artifact " + k)
    check(
        pair(out, "EpochDraw") == json.loads((HERE / "build.json").read_bytes()),
        "different draw program",
    )
    return out
