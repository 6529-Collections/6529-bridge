"""Build and run the bounded conditional credit checks offline."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from shutil import disk_usage

from eth_hash.auto import keccak

from reader.codec import check

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAMES = ("R20Weights", "VoteOnly", "Projection")


def fingerprints(out):
    result = {}
    for name in NAMES:
        artifact = json.loads((out / (name + ".sol") / (name + ".json")).read_bytes())
        pair = [bytes.fromhex(artifact[k]["object"].removeprefix("0x")) for k in ("bytecode", "deployedBytecode")]
        result[name] = dict(size=[len(b) for b in pair], digest=[keccak(b).hex() for b in pair])
    return result


def verify(out):
    got = fingerprints(out)
    check(got == json.loads((HERE / "build.json").read_bytes()), "different vote artifacts")
    original = json.loads((HERE.parent / "r20_weights/build.json").read_bytes())
    check(all(got[k] == original[k] for k in ("R20Weights", "Projection")), "different baseline")


def _compile(work):
    work = Path(work).resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "expected a new external work directory")
    check(disk_usage(work.parent).free > 19 * 2**30, "insufficient reserve")
    work.mkdir()
    for name in ["foundry.toml", "test/r19/native/NativeFfg.sol",
                 "research/r20_vote_only/VoteOnly.sol", "research/r20_vote_only/VoteOnly.t.sol",
                 *(f"research/r20_weights/{n}.sol" for n in ("IR20Roots", "Projection", "R20Weights"))]:
        content = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        if name == "foundry.toml":
            check(sha256(content).hexdigest() == "e1d04366f729619f2617a0a503f8cac707f96a6843238e7fb749efae9b970161",
                  "different build profile")
            path = work / name
        else:
            path = work / name.replace("research/", "test/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    subprocess.run(["forge", "test", "--root", str(work), "--offline", "-j", "2"],
                   cwd=work, check=True, stdin=subprocess.DEVNULL)
    return work / "work/foundry-out"


def build(work):
    out = _compile(work)
    verify(out)
    return out
