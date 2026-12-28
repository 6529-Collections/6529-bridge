"""Verify the exact 02b guest statement in a separate, pinned offline executable."""

import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from reader.codec import check
from tools.r19.sepolia import ROOT, raw
from tools.r19.shs_cost import fixed

from .statement import ALTERED, EXPECTED, METADATA_SHA, PROFILE_SHA

CHECKER_SHA = "ed4b9b44b9306ac02d3e799f5868aa123667646ac8f98ea8de1b3c140053be46"
PROOF_SHA = "8ffd42cb37f320e2baffe6fa91758d6c996941d413b9ed8c135d7e69e87202c5"
IV = "1f0f2c1b8751ceaebcc5ea43e28a28c72cff189f7ad41c064e2fee6594e0e2e7"


def statement(result):
    check(
        result["proofVerifiedOnChain"] is False
        and result["metadataSha256"] == METADATA_SHA
        and result["profileSha256"] == PROFILE_SHA,
        "different trial or verifier",
    )
    check(
        result["public32"] == EXPECTED
        and len(raw(result["projection"])) == 256
        and raw(result["projection"])[:32] == raw(EXPECTED)
        and result["altered"] == ALTERED,
        "different EVM statement",
    )
    return result["public32"][2:], result["altered"][2:]


def verify(binary, temp, metadata, proof, claim, *, valid):
    exp, body = temp / "statement.bin", temp / "proof.bin"
    exp.write_bytes(metadata)
    body.write_bytes(proof)
    proc = subprocess.run(
        [str(binary), "verify-frames", str(exp), str(body)],
        check=False,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        cwd=temp,
        timeout=45,
        text=True,
    )
    fields = dict(x.split("=", 1) for x in proc.stdout.split() if "=" in x)
    check(
        fields.get("iv") == IV and fields.get("claim") == claim,
        "different program or public input",
    )
    if valid:
        check(
            proc.returncode == 0
            and fields["keccak_rows"] == "7736"
            and fields["log_inv_rate"] == "4"
            and fields["proof_bytes"] == str(len(proof))
            and fields["duties"] == "24",
            "offline proof failed",
        )
    else:
        check(
            proc.returncode == 1 and "proof refused" in proc.stderr,
            "expected proof refusal",
        )


def run(work, checker, proof):
    work = work.resolve()
    check(not work.is_relative_to(ROOT), "use the external replay directory")
    claim, altered = statement(json.loads((work / "results.json").read_bytes()))
    expected = fixed(work / "input.bin", METADATA_SHA)
    blob = fixed(proof, PROOF_SHA)
    binary = checker.resolve(strict=True)
    fixed(binary, CHECKER_SHA)
    # The final byte of the first 176-byte frame is part of the detached proposal hash.
    changed = bytearray(expected)
    changed[175] ^= 1
    with TemporaryDirectory(dir=work) as directory:
        temp = Path(directory)
        verify(binary, temp, expected, blob, claim, valid=True)
        verify(binary, temp, changed, blob, altered, valid=False)
        verify(binary, temp, expected, blob[:-1], claim, valid=False)
        verify(binary, temp, expected, blob, claim, valid=True)
    return {
        "public32": EXPECTED,
        "guestIv": IV,
        "proofVerifiedOnChain": False,
        "checkerSha256": CHECKER_SHA,
        "proofSha256": PROOF_SHA,
        "bytes": len(blob),
        "validRuns": 2,
        "changedDetachedHashRefused": ALTERED,
        "truncatedRefused": True,
        "pragueFloorProofExcludingBase": 10 * (len(blob) * 4 - 3 * blob.count(0)),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("checker", type=Path)
    parser.add_argument("proof", type=Path)
    print(json.dumps(run(**vars(parser.parse_args())), indent=2))
