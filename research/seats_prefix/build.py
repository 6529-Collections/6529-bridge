"""Build the isolated 64-seat registered BLS prefix. Offline only."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import ROOT, replace

HERE = Path(__file__).resolve().parent
ROSTER = "test/r19/native/NativeRoster.sol"
WINDOW = "test/r19/shs/BlsWindow.sol"


def adapt(source):
    source = replace(source, "MAX_KEYS = 32;", "MAX_KEYS = 64;")
    # The packed order stores one byte per entry. Neither Rule 1 nor
    # Rule 2 has roster-slot proposers. Never use a truncated permutation.
    source = replace(source, "        d.accountOrder = byAccount(entries);",
                     "        if (entries.length <= 32) d.accountOrder = byAccount(entries);")
    return replace(source, "        if (slot == 0 || version == 0",
                   "        if (version >= 3 && d.ids.length > 32) revert WrongProposer();\n"
                   "        if (slot == 0 || version == 0")


def fingerprint(artifacts):
    result = {}
    for name in ("BlsWindow", "NativeEvidence", "NativeBody"):
        path = artifacts / (name + ".sol") / (name + ".json")
        obj = json.loads(path.read_bytes())
        code = [bytes.fromhex(obj[k]["object"].removeprefix("0x")) for k in ("bytecode", "deployedBytecode")]
        result[name] = dict(size=[len(v) for v in code], keccak=[keccak(v).hex() for v in code])
    return result


def verify_build(artifacts):
    check(fingerprint(artifacts) == json.loads((HERE / "build.json").read_bytes()), "different prefix bytecode")


def build(work):
    work = Path(work).resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "choose a new external directory")
    work.mkdir()
    for name, expected in json.loads((HERE / "sources.json").read_bytes()).items():
        data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == expected, "different input " + name)
        if name == ROSTER:
            data = adapt(data.decode()).encode()
        path = work / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    subprocess.run(["forge", "build", WINDOW, "--root", str(work), "--offline", "-j", "2"],
                   cwd=work, check=True, stdin=subprocess.DEVNULL)
    artifacts = work / "work/foundry-out"
    verify_build(artifacts)
    return artifacts
