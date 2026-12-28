"""Build an isolated 02b reader for an indexed, proved vote. Preserve the reference."""

import argparse
import json
import subprocess
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from tools.r19.sepolia import ROOT

BASE = "test/r19/shs/"
CONTRACT = "research/stone_duty/DutyReceipt.sol"
READER = "research/shs_quorum/QuorumRead.sol"
PINS = {
    "TrialDuties": "33dc86366e5aa3a181e177884094f14679355f66abf7409edc91cf39967a7017",
    "NativeShsPieces": "60664e3b243f0a167bf17e944ee10348554f6e92fe5c0b227be38739aa9364f8",
    "ShsLink": "2689b2ee0da7ebe3f415fe989c18c5e3ba90be958119fb5a17f43fba6b3604c7",
}
CHANGES = {
    "TrialDuties": [
        (
            "import {NativeShs}",
            'import {DutyReceipt} from "../../../research/stone_duty/DutyReceipt.sol";\nimport {NativeShs}',
        ),
        (
            "NativeShs public immutable verifier;",
            "NativeShs public immutable verifier;\n    DutyReceipt public immutable receipt;",
        ),
        (
            "bytes memory registration\n    ) {",
            """bytes memory registration,
        DutyReceipt confirmed
    ) {
        if (window.grantPin() != 0 || confirmed.domain() == 0) revert BadSetup();
        receipt = confirmed;""",
        ),
        ("enrolled, verifier, prefix.config()", "enrolled, checker, prefix.config()"),
        (
            "NativeDuty.Grant memory g = grants[index];",
            """NativeDuty.Grant memory g = grants[index];
        NativeShs checker = verifier;
        if (role == 1 && duty == 313) {
            if (index != 4 || included != 314 || sig.length != 32 || g.firstSlot != 288) revert InvalidDuty();
            checker = NativeShs(address(receipt));
        } else if (sig.length != 2264) revert InvalidDuty();""",
        ),
    ],
    "NativeShsPieces": [
        (
            "if (signatures[i].length != SIZE) revert WrongPiece();",
            """// The duty reader has already required a matching seven-output proof.
            if (count == 2 && i == 1 && signatures[i].length == 32) {
                nodes[i] = _leaf(i, bytes32(signatures[i]));
                continue;
            }
            if (signatures[i].length != SIZE) revert WrongPiece();""",
        ),
    ],
    "ShsLink": [
        (
            'keccak256("6529.ShsLink.v1"), window.plan(), d.manifest()',
            'keccak256("6529.StoneLink.v1"), window.plan(), d.manifest(), d.receipt().domain()',
        ),
        ("            3\n        );", "            5\n        );"),
        (
            "e <= accepted.epoch || e < 36 || e > 38",
            "e != 37 || accepted.epoch != 33 || link.suffix[2].vote.length != 32",
        ),
        (
            "uint64 e = link.selected.state.epoch;",
            """if (keccak256(msg.data[4:]) != keccak256(abi.encode(link))) revert BadSequence();
        uint64 e = link.selected.state.epoch;""",
        ),
    ],
}


def adapt(name, src, changes=CHANGES):
    check(sha256(src.encode()).hexdigest() == PINS[name], "unexpected original " + name)
    for old, new in changes[name]:
        check(src.count(old) == 1, "ambiguous hook " + old)
        src = src.replace(old, new)
    return src


def read(out, name):
    return json.loads((out / (name + ".sol") / (name + ".json")).read_bytes())


def build(base, work, changes=CHANGES, contract=CONTRACT):
    """Take source names from a clean build of QuorumRead and ShsLink."""
    work.mkdir()
    staged = work / "source"
    sources = {"foundry.toml", contract, READER}
    for unit in ("ShsLink", "QuorumRead", "StateFacts", "TrialDuties"):
        sources.update(read(base, unit)["metadata"]["sources"])
    hashes = {}
    patched = set()
    for name in sorted(sources):
        p = Path(name)
        check(
            not p.is_absolute() and not p.drive and ".." not in p.parts,
            "invalid source path",
        )
        src = (ROOT / p).read_text(encoding="utf8")
        if name == BASE + p.name and p.stem in PINS:
            src = adapt(p.stem, src, changes)
            patched.add(p.stem)
        target = staged / p
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(src.encode())
        hashes[name] = sha256(target.read_bytes()).hexdigest()
    check(patched == PINS.keys(), "missing source")
    out = work / "out"
    subprocess.run(
        [
            "forge",
            "build",
            "--offline",
            "--no-cache",
            "-j",
            "2",
            "--root",
            str(staged),
            "--out",
            str(out),
            "--cache-path",
            str(work / "cache"),
            BASE + "ShsLink.sol",
            READER,
            contract,
        ],
        cwd=staged,
        check=True,
        stdin=subprocess.DEVNULL,
        timeout=300,
    )
    code = {}
    for unit in (Path(contract).stem, "TrialDuties", "ShsLink", "QuorumRead"):
        art = read(out, unit)
        code[unit] = {}
        for key, limit in (("bytecode", 49152), ("deployedBytecode", 24576)):
            body = bytes.fromhex(art[key]["object"].removeprefix("0x"))
            check(0 < len(body) <= limit, "wrong contract size " + unit)
            code[unit][key] = [len(body), sha256(body).hexdigest()]
        print(unit, *(v[0] for v in code[unit].values()))
    (work / "build.json").write_bytes(
        json.dumps(
            {"original": PINS, "source": hashes, "code": code}, indent=2
        ).encode()
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("direct", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    build(args.direct.resolve(), args.work.resolve())
