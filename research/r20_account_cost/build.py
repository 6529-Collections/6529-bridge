"""Compile the isolated account comparison with unmodified baseline artifacts."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage

from eth_hash.auto import keccak

from reader.codec import check

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAMES = (
    "R20Weights",
    "AccountBinding",
    "Projection",
    "PairProjection",
    "LegacyPairs",
    "FourSeats",
    "R20LegacyWeights",
)


def fingerprints(out):
    result = {}
    for name in NAMES:
        artifact = json.loads((out / (name + ".sol") / (name + ".json")).read_bytes())
        pair = [
            bytes.fromhex(artifact[k]["object"].removeprefix("0x"))
            for k in ("bytecode", "deployedBytecode")
        ]
        result[name] = {
            "size": [len(b) for b in pair],
            "digest": [keccak(b).hex() for b in pair],
        }
    return result


def verify(out):
    got = fingerprints(out)
    check(
        got == json.loads((HERE / "build.json").read_bytes()),
        "different account artifacts",
    )
    original = json.loads((HERE.parent / "r20_weights/build.json").read_bytes())
    check(
        all(
            got[k] == original[k]
            for k in ("R20Weights", "Projection", "R20LegacyWeights")
        ),
        "different baseline",
    )


def _derive(content):
    # Preserve the old page and key checks. Change only the width of
    # the preimage and append the authenticated account after each key.
    check(
        sha256(content).hexdigest()
        == "9e97f7bdb3c9935eacd04ed97936546cb42f80c6658fdfc595a0ebeac008f01a",
        "different historical binding",
    )
    return (
        content.replace(b"R20LegacyWeights", b"LegacyPairs")
        .replace(b"count * 48", b"count * 80")
        .replace(b"add(first, j), 48", b"add(first, j), 80")
        .replace(
            b"pointHash := keccak256(dst, 48)",
            b"pointHash := keccak256(dst, 48)\n"
            b"                extcodecopy(page, add(dst, 48), add(row, 41), 32)",
        )
    )


def _compile(work):
    work = Path(work).resolve()
    check(
        not work.exists() and not work.is_relative_to(ROOT),
        "expected a new external work directory",
    )
    check(disk_usage(work.parent).free > 19 * 2**30, "insufficient reserve")
    work.mkdir()
    for name in [
        "foundry.toml",
        *(
            f"research/r20_account_cost/{n}.sol"
            for n in (
                "AccountBinding",
                "AccountBinding.t",
                "PairProjection",
                "FourSeats",
            )
        ),
        *(
            f"research/r20_weights/{n}.sol"
            for n in ("IR20Roots", "Projection", "R20Weights", "R20LegacyWeights")
        ),
    ]:
        content = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        if name == "foundry.toml":
            check(
                sha256(content).hexdigest()
                == "e1d04366f729619f2617a0a503f8cac707f96a6843238e7fb749efae9b970161",
                "different build profile",
            )
            path = work / name
        else:
            path = work / name.replace("research/", "test/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        if name.endswith("/R20LegacyWeights.sol"):
            (path.parent / "LegacyPairs.sol").write_bytes(_derive(content))
    subprocess.run(
        ["forge", "test", "--root", str(work), "--offline", "-j", "2"],
        cwd=work,
        check=True,
        stdin=subprocess.DEVNULL,
    )
    return work / "work/foundry-out"


def build(work):
    out = _compile(work)
    verify(out)
    return out
