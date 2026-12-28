"""Build and run the bounded weight-table checks offline."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAMES = ("R20Weights", "R20LegacyWeights", "R20FirstWeights", "Projection")


def fingerprints(out):
    result = {}
    for name in NAMES:
        artifact = json.loads((out / (name + ".sol") / (name + ".json")).read_bytes())
        pair = [bytes.fromhex(artifact[k]["object"].removeprefix("0x")) for k in ("bytecode", "deployedBytecode")]
        result[name] = dict(size=[len(b) for b in pair], digest=[keccak(b).hex() for b in pair])
    return result


def verify(out):
    check(fingerprints(out) == json.loads((HERE / "build.json").read_bytes()), "different weight artifacts")


def _compile(work):
    work = Path(work).resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "expected a new external work directory")
    work.mkdir()
    for name in ["foundry.toml", *(f"research/r20_weights/{n}.sol" for n in (*NAMES, "IR20Roots", "R20Weights.t"))]:
        content = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        if name == "foundry.toml":
            check(sha256(content).hexdigest() == "e1d04366f729619f2617a0a503f8cac707f96a6843238e7fb749efae9b970161",
                  "different build profile")
            path = work / name
        else:
            path = work / "test" / Path(name).name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    subprocess.run(["forge", "test", "--root", str(work), "--offline", "-j", "2"],
                   cwd=work, check=True, stdin=subprocess.DEVNULL)
    return work / "work/foundry-out"


def build(work):
    out = _compile(work)
    verify(out)
    return out
