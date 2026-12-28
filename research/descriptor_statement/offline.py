"""Recheck private receipts and pass only the EVM digest and proof to a pinned local checker."""

import argparse
import json
import subprocess
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.shs_quorum.report import reconcile, totals
from tools.r19.sepolia import raw

from .expected import GUEST_PROOFS, PINS
from .grant import GRANTS

CHECKER = "2e82fb7640b0418fd90735e69e1aa37a70736b46d432e3f2158386f36b7a9520"
PROGRAM = {
    1000: ("05", "69df48127f8016e58f82453811b8e348b8d4867ff4bcc1b8c18357bdb840bb2a"),
    2000: ("06", "ceda3fe00a327c40aa9754be1a9516e374f41ead77b34d0d5f2f8ed05cd2c5de"),
}


GRANT_CHECKER = "b7078baa2d8a6d0827601039480bcee0c742a51b32f2a72c387418ec8364e1da"
GRANT_PROGRAM = {
    1000: ("05", "abc7e9b9b5e2ab52abf94cf6c06c50be6390eb363ab035b78550fbed4083f97e"),
    2000: ("06", "46a2751b134fd78b0034506799305b168122aa0d23f8faec2af7d219160c650e"),
}
GRANT_PROOFS = {
    1000: "2bc517281ec263e2bf9d84a0909503a48ba134a4bd836d80279ab0918b2f70f5",
    2000: "5586504ccb1e0c91a4ee82f5a5f93600cd649de477ed879d275d2e7c0fe9515d",
}


SEGMENTS = {
    "GrantRequest": (
        5,
        1550115,
        "57bc0120c38f5fdf6e5abc91b7c1ef5198df49c489837ea40fbc6df2fd81f359",
        "4fc4530ca448d7fba41edd71f0f997f31f64626a18eedfe50eeebc0bfdd921ec",
    ),
    "DescriptorRequest": (
        3,
        1483335,
        "fa932f649b79e657ad539675413858a363b67c26634fdf0df1d56812c754c1ab",
        "47ab1ccae6de1e83ca88757bc86c53c77bbe7345be3545b1dff2c83089ca972b",
    ),
}


def checker_inputs(result):
    size = result["seats"]
    mode = result.get("mode", "indexed")
    check(mode in ("grant", "indexed", "fast") and size in PINS, "profile")
    grant = GRANTS[size] if mode == "grant" else None
    check(result.get("grantSha256") == grant, "different grant")
    if size == 4096:
        request = "GrantRequest" if grant else "DescriptorRequest"
        segments, rows, proof, executable = SEGMENTS[request]
        return request, (segments, rows), proof, executable
    if grant:
        return "GrantRequest", GRANT_PROGRAM[size], GRANT_PROOFS[size], GRANT_CHECKER
    return "DescriptorRequest", PROGRAM[size], GUEST_PROOFS[size], CHECKER


def data_gas(data):
    """Data component of the Prague floor, without transaction base or execution."""
    return 10 * (4 * len(data) - 3 * data.count(0))


def comparison(work):
    result = json.loads((work / "report.json").read_bytes())
    tape = (work / "calls.jsonl").read_bytes()
    check(sha256(tape).hexdigest() == result["callsSha256"], "different receipt inputs")
    check(
        not result["proofVerifiedOnChain"]
        and result["expectedSha256"] == PINS[result["seats"]],
        "scope",
    )
    name, *_ = checker_inputs(result)
    rows = result["receipts"]
    for i, (row, tx) in enumerate(zip(rows, tape.splitlines(), strict=True), 1):
        reconcile(
            {k: v for k, v in row.items() if k != "events" or "recipient" in row},
            json.loads(tx),
            i,
        )
    ok = [
        r
        for r in rows
        if r["action"] in (name + ".begin", name + ".extend") and r["accepted"]
    ]
    no = [r for r in rows if not r["accepted"]]
    check(
        1 <= result["batch"] <= 9
        and len(ok) == 1 + (9 + result["batch"] - 1) // result["batch"]
        and ok[0]["action"] == name + ".begin"
        and all(r["action"] == name + ".extend" for r in ok[1:])
        and totals(ok) == result["costs"]["request"]
        and totals(no) == result["costs"]["refusals"]
        and max(r["gas"] for r in ok) == result["costs"]["peakRequestGas"]
        and len({r["sender"] for r in ok}) == 2,
        "different requests",
    )
    check(
        (work / "input.bin").read_bytes() == raw(result["public32"])
        and (work / "other.bin").read_bytes() == raw(result["unverifiedOther"])
        and result["public32"] != result["unverifiedOther"],
        "different EVM outputs",
    )
    return result


def run(work, checker, proof):
    report = comparison(work)
    _, program, proof_pin, checker_pin = checker_inputs(report)
    segmented = report["seats"] == 4096
    data = proof.read_bytes()
    check(sha256(data).hexdigest() == proof_pin, "different guest proof")
    check(
        sha256(checker.read_bytes()).hexdigest() == checker_pin, "different executable"
    )

    def invoke(name):
        return subprocess.run(
            [
                str(checker.resolve()),
                *([] if segmented else [program[0]]),
                str((work / name).resolve()),
                str(proof.resolve()),
            ],
            check=False,
            cwd=work,
            timeout=60,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )

    rejected = invoke("other.bin")
    check(
        rejected.returncode != 0
        and "proof refused" in rejected.stderr + rejected.stdout,
        "wrong proposal hash",
    )
    valid = invoke("input.bin")
    check(valid.returncode == 0, "proof refused")
    verified = dict(field.split("=", 1) for field in valid.stdout.split())
    if segmented:
        # These two verifier binaries each fix every IV, span and row
        # count, and require the full ordered bundle over one digest.
        check(
            (int(verified["segments"]), int(verified["rows"])) == program
            and int(verified["frames"]) == 9
            and int(verified["bytes"]) == len(data),
            "different bundle",
        )
    else:
        check(
            (verified["profile"], verified["iv"]) == program
            and verified["log_inv_rate"] == "4"
            and int(verified["proof_bytes"]) == len(data),
            "different program",
        )
    check(
        verified["verified"] == "1" and verified["claim"] == report["public32"][2:],
        "different verification",
    )
    result = {
        k: report[k]
        for k in (
            "public32",
            "seats",
            "batch",
            "bootstrap",
            "selected",
            "state",
            "target",
            "support",
            "endorsing",
            "costs",
            "callsSha256",
        )
    }
    result.update(
        mode=report.get("mode", "indexed"),
        grantSha256=report.get("grantSha256"),
        checkerSha256=checker_pin,
        proofSha256=proof_pin,
        offChain=verified,
        proofVerifiedOnChain=False,
        changedProposalRefused=True,
        dataFloorBeforeBase=data_gas(data),
    )
    with (work / "checked.json").open("x", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(valid.stdout.strip(), "changed proposal refused")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("work", "checker", "proof"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    run(args.work, args.checker, args.proof)
