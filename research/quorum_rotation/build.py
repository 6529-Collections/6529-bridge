"""Build the original and a separate instrumented copy for the local rehearsal."""

import argparse
import json
import subprocess
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.shs_quorum import prover
from tools.r19.sepolia import ROOT

DIRECT = "test/r19/shs/RotationLink.sol"
SHA = "522628fbdcf08c9c183b5996fa60a17c7df18c4293b327a8336fe6e7547f83cd"
PROGRAM = "7a6680374afe150b5b2ef9bb2916b1bfaa9e298ef29846d3169de50b8c3df320"
HOOKS = [
    (
        "/// Three direct updates",
        (
            'import {Arithmetic, WeightProof} from "../../../research/quorum_rotation/Arithmetic.sol";\n\n'
            "/// Three direct updates"
        ),
    ),
    ("is IStateBridge {", "is IStateBridge, Arithmetic {"),
    ("bytes32 middle;\n    }", "bytes32 middle;\n        Ballots votes;\n    }"),
    (
        "Wire.Prior memory prior\n    ) {",
        "Wire.Prior memory prior,\n        WeightProof verifier_\n    ) Arithmetic(verifier_) {",
    ),
    ("6529.RotationLink.v1", "6529.LocalQuorumRotation.v1"),
    ("address(proofs).codehash)", "address(proofs).codehash, PROGRAM)"),
    (
        "Period memory period, FinalizedState memory selected)",
        "Period memory period, FinalizedState memory selected, Ballots memory votes)",
    ),
    (
        "w.ffg = f;",
        """votes.prior = b.prior;
        votes.seen = b.seen;
        votes.previousWeight = f.previousWeight;
        votes.currentWeight = f.currentWeight;
        w.ffg = f;""",
    ),
    (
        "Short.Work memory w = _open(proof, period, selected);",
        """Ballots memory votes;
        Short.Work memory w = _open(proof, period, selected, votes);""",
    ),
    (
        "            (w, endorsing) = _one",
        """            // Snapshot before the boundary clears participation and counts the late duty.
            if (i == 8) {
                votes.timely = w.seen;
                votes.timelyWeight = w.ffg.currentWeight;
            }
            (w, endorsing) = _one""",
    ),
    (
        "            candidates[w.head] = Candidate(w, proof.middle);",
        """            votes.timely = w.seen;
            votes.timelyWeight = endorsing;
            _requireProof(lists, period.roster, votes, 0, endorsing);
            candidates[w.head] = Candidate(w, proof.middle, votes);""",
    ),
    (
        "            emit Qualified(w.head, selected.blockRoot);",
        """            emit Qualified(w.head, selected.blockRoot);
        } else {
            Wire.Frame calldata last = proof.suffix[8];
            uint32 late = last.vote.length == 0 ? 0 : uint32(1) << last.voter;
            _requireProof(lists, period.roster, votes, late, w.ffg.previousWeight);""",
    ),
    (
        "        emit Carried(575,",
        """        // Only the old roster can price a duty assigned to slot 575.
        _requireProof(lists, duties.roster(FIRST), pending.votes, uint32(1) << input.first.voter, w.ffg.previousWeight);
        emit Carried(575,""",
    ),
]


def adapt(text):
    check(sha256(text.encode()).hexdigest() == SHA, "unexpected RotationLink source")
    for old, new in HOOKS:
        check(text.count(old) == 1, f"wrong hook site: {old}")
        text = text.replace(old, new)
    return text


def compile_route(root, out):
    subprocess.run(
        [
            "forge",
            "build",
            "--offline",
            "--no-cache",
            "-j",
            "2",
            "--root",
            str(root),
            "--out",
            str(out),
            "--cache-path",
            str(out.with_suffix(".cache")),
            "test/r19/shs/RotationRelay.sol",
            "test/r19/state/StateFacts.sol",
            DIRECT,
        ],
        cwd=root,
        check=True,
        stdin=subprocess.DEVNULL,
        timeout=300,
    )


def build(work, app, compiler):
    work.mkdir()
    direct = work / "direct"
    compile_route(ROOT, direct)
    source = work / "source"
    members = {"foundry.toml", "research/quorum_rotation/Arithmetic.sol"}
    for name in ("RotationLink", "RotationRelay", "StateFacts"):
        obj = json.loads((direct / (name + ".sol") / (name + ".json")).read_bytes())
        members.update(obj["metadata"]["sources"])
    pins = {}
    for name in sorted(members):
        check(
            not Path(name).is_absolute() and ".." not in Path(name).parts,
            "unexpected source",
        )
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (ROOT / name).read_text(encoding="utf8")
        if name == DIRECT:
            text = adapt(text)
        target.write_bytes(text.encode())
        pins[name] = sha256(target.read_bytes()).hexdigest()
    assisted = work / "assisted"
    compile_route(source, assisted)
    _, name, runtime, program = prover.prepare(app, "tiny", compiler, assisted)
    check(program["runtimeKeccak"] == PROGRAM, "different verifier runtime")
    program["compilerFixture02b"] = {
        k: program.pop(k) for k in ("words", "proofKeccak", "proofBytes")
    }
    path = assisted / (name + ".sol") / (name + ".json")
    contract = json.loads(path.read_bytes())
    contract["deployedBytecode"] = {"object": "0x" + runtime.hex()}
    path.write_bytes(json.dumps(contract).encode())
    info = {"sources": pins, "original": SHA, "program": program}
    (work / "build.json").write_bytes(json.dumps(info, indent=2).encode())
    for folder in (direct, assisted):
        code = json.loads(
            (folder / "RotationLink.sol" / "RotationLink.json").read_bytes()
        )
        print(
            folder.name,
            *[
                (len(code[k]["object"]) - 2) // 2
                for k in ("bytecode", "deployedBytecode")
            ],
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("work", "app", "compiler"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    build(args.work.resolve(), args.app.resolve(), args.compiler.resolve())
