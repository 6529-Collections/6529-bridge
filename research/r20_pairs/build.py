"""Private isolated build. No changes to the reference files."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage

from reader.codec import check
from research.r20_draw.build import pair

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROGRAMS = (
    "PairWeights",
    "PairBook",
    "PairDraw",
    "PairHandover",
    "Handover",
    "FixedHistory",
)


def compile_trial(work):
    check(
        not work.exists() and not work.is_relative_to(ROOT),
        "use a new external directory",
    )
    check(disk_usage(work.parent).free > 19 * 2**30, "insufficient reserve")
    sources = json.loads((HERE / "sources.json").read_bytes())
    work.mkdir()
    for name, digest in sources.items():
        content = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(content).hexdigest() == digest, "different source " + name)
        if name == "foundry.toml" or name.endswith(".sol"):
            path = work / name
            if name.startswith("research/") and not name.startswith("research/r20/"):
                path = work / name.replace("research/", "test/")
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(content)
    for path in HERE.glob("*.sol"):
        target = work / "test/r20_pairs" / path.name
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    (work / "test/r20/Include.sol").write_text(
        "// SPDX-License-Identifier: MIT\npragma solidity 0.8.37;\n"
        'import {PairHandover} from "../../research/r20/PairHandover.sol";\n'
        'import {Handover} from "../../research/r20/Handover.sol";\n',
        encoding="utf-8",
    )
    subprocess.run(
        ["forge", "test", "--root", str(work), "--offline", "-j", "2"],
        cwd=work,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    return work / "work/foundry-out"


def fingerprints(out):
    return {k: pair(out, k) for k in PROGRAMS}


def build(work):
    out = compile_trial(work)
    check(
        fingerprints(out) == json.loads((HERE / "build.json").read_bytes()),
        "different artifacts",
    )
    return out
