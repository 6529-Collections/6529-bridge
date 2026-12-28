"""Build the registered local bridge with mandatory proof checks on every selected duty."""

import argparse
from pathlib import Path

from research.stone_duty.build import CHANGES as SINGLE
from research.stone_duty.build import build

CONTRACT = "research/stone_batch/ProofTable.sol"
CHANGES = {
    "TrialDuties": [
        (
            "import {NativeShs}",
            'import {ProofTable} from "../../../research/stone_batch/ProofTable.sol";\nimport {NativeShs}',
        ),
        (
            "NativeShs public immutable verifier;",
            "ProofTable public immutable receipt;",
        ),
        (
            "bytes memory init,\n        bytes memory registration",
            "ProofTable confirmed,\n        bytes memory registration",
        ),
        (
            "verifier = new NativeShs(init);",
            """if (window.grantPin() != 0 || confirmed.domain() == 0) revert BadSetup();
        receipt = confirmed;""",
        ),
        (
            "NativeDuty.Grant memory g = grants[index];",
            """NativeDuty.Grant memory g = grants[index];
        if (sig.length != 32 || g.firstSlot != 288 || duty < 312 || duty > 320) revert InvalidDuty();""",
        ),
        (
            "enrolled, verifier, prefix.config()",
            "enrolled, NativeShs(address(receipt)), prefix.config()",
        ),
    ],
    "NativeShsPieces": [
        (
            "if (signatures[i].length != SIZE) revert WrongPiece();",
            """// Require the digest from the verified duty. The descriptor still commits to the original bytes.
            if (signatures[i].length != 32) revert WrongPiece();""",
        ),
        (
            "nodes[i] = _leaf(i, keccak256(signatures[i]));",
            "nodes[i] = _leaf(i, bytes32(signatures[i]));",
        ),
    ],
    "ShsLink": [
        (
            SINGLE["ShsLink"][0][0],
            'keccak256("6529.StoneAll.v1"), window.plan(), d.manifest(), d.receipt().domain()',
        ),
        ("            3\n        );", "            7\n        );"),
        ("e <= accepted.epoch || e < 36 || e > 38", "e != 37 || accepted.epoch != 33"),
        SINGLE["ShsLink"][-1],
    ],
}


def triple():
    """The groups-of-three guest has a different receipt table and reader profile."""
    changes = {
        name: [(old, new.replace("ProofTable", "TripleTable")) for old, new in hooks]
        for name, hooks in CHANGES.items()
    }
    hooks = changes["ShsLink"]
    hooks[0] = hooks[0][0], hooks[0][1].replace("StoneAll.v1", "StoneTriples.v1")
    hooks[1] = hooks[1][0], "            9\n        );"
    return changes, CONTRACT.replace("ProofTable", "TripleTable")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("direct", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--triple", action="store_true")
    args = parser.parse_args()
    variant = triple() if args.triple else (CHANGES, CONTRACT)
    build(args.direct.resolve(), args.work.resolve(), *variant)
