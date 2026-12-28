"""Replay the sealed reweighting trial on a fresh loopback chain and print one JSON summary."""

import argparse
import json
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

from eth_abi import decode

from reader.codec import blob, check, num, parse
from tools.r19.daily_cost import chain
from tools.r19.native_relay import FFG
from tools.r19.shs_cost import Lab

from .build import build
from .day2 import BLOCKS, CLOSED, PIN, PROFILE, _profile, load
from .replay import NAME, ZERO, install
from .signed import _read


def _point(row):
    return row["epoch"], blob(row["root"])


def _finality(proof):
    # StateProof header, open key 0c1a, present tag and 149-byte Finality.
    value = proof[510:659]
    check(
        proof[503:510] == bytes.fromhex("0c1a0100000095")
        and value[:4] == bytes.fromhex("0c1a0001"),
        "missing finality record",
    )
    points = [(num(value[i : i + 8]), value[i + 8 : i + 40]) for i in (5, 45, 85)]
    return (
        value[4],
        *points,
        num(value[125:133]),
        num(value[133:141]),
        num(value[141:149]),
    )


def compile_reader(directory, work):
    from .source import bootstrap

    check(
        shutil.disk_usage(Path(work).resolve().parent).free > 19 * 2**30, "disk reserve"
    )
    clock, pin, _ = bootstrap(Path(directory) / "profile.json", PROFILE, 18)
    check(pin == PIN, "wrong trial bootstrap")
    return build(work, clock, pin)


def compare(directory, artifacts):
    directory = Path(directory).resolve(strict=True)
    clock, pin, initial, lists, frames, openings = load(directory)
    digests = parse(_read(directory, "CLOSED.json", CLOSED))["sha256"]

    def rows(name):
        return parse(_read(directory, name, digests[name]))

    states = rows("history/states.json")
    finals = rows("history/finalizations.json")
    item, _ = _profile(directory)
    artifacts = Path(artifacts).resolve(strict=True)
    rejected = {}
    checkpoints = {}
    checked = 0

    class Comparison(Lab):
        def push(self, name, method, *args, **kw):
            nonlocal checked
            if method == "relay":
                (frame,) = args[0]
                height = frame[1][2]
                if height == 240:
                    check(frame[0].count(item) == 1, "expected unique daily item")
                    changed = frame[0].replace(item, item[:-1] + bytes([item[-1] ^ 1]))
                    super().push(
                        name,
                        method,
                        [(changed, *frame[1:])],
                        seat=2,
                        refused="WrongCommitment()",
                    )
                    check(
                        self.call(name, "head") == blob(states[239]["root"]),
                        "head advanced after changed item",
                    )
                    rejected["changedDailyItem"] = self.receipts[-1]["gas"]
            if method == "openRoster" and args[0] == 20747:
                super().push(
                    name, method, 20747, lists[20746], seat=2, refused="WrongRoster()"
                )
                rejected["previousList"] = self.receipts[-1]["gas"]
            result = super().push(name, method, *args, **kw)
            if method == "relay":
                row = states[height]
                (state,) = decode([FFG], self.call(name, "finality"))
                check(
                    state[2] == _point(row["justified"])
                    and state[3] == _point(row["finalized"]),
                    "different native checkpoint",
                )
                check(
                    self.call(name, "mix") == blob(row["randaoMix"]),
                    "different randomness mix",
                )
                if height in openings:
                    check(
                        state == _finality(openings[height]["0x0c1a"]),
                        "different finality preimage",
                    )
                    checked += 1
                if height < 280:
                    check(
                        self.call(name, "authorized", 20747) == ZERO,
                        "premature authorization",
                    )
                if height in (280, 287, 288, 320, 327, 328, 335, 336, 343, 344):
                    checkpoints[height] = {
                        "justified": state[2][0],
                        "finalized": state[3][0],
                        "previousWeight": state[4],
                        "currentWeight": state[5],
                    }
            return result

    with chain() as rpc:
        lab = Comparison(rpc, artifacts)
        data = install(lab, clock, pin, initial, lists, frames, batch=1)
        observations = data["observations"]
        check(
            len(observations) == len(finals) == 40 and checked == 91,
            "different observation count",
        )
        verified = 0
        for record in finals:
            o = observations[record["epoch"]]
            check(
                o[0][1] == blob(record["root"]) and o[1] == o[2] == record["at"],
                "different observation",
            )
            if record["at"] in openings:
                proof = openings[record["at"]]["0x0c1a"]
                check(
                    decode(["bool"], lab.call(NAME, "verifyRealization", o, proof))[0],
                    "wrong realization",
                )
                verified += 1
        absent = [
            i
            for i, entry in enumerate(lists[20747])
            if not decode(["bool"], lab.call(NAME, "seen", 40, entry[3]))[0]
        ]
        check(absent == [1] and verified == 17, "wrong omission or missing realization")
        check(
            data["authorizations"][20747]
            == (observations[33][0][1], observations[33][0][10], 280, 280),
            "wrong old authority",
        )
        check(
            checkpoints[327]["currentWeight"]
            == checkpoints[328]["previousWeight"]
            == 114000,
            "incorrect carried weight",
        )
        Lab.push(lab, NAME, "relay", frames[-1:], seat=2, refused="WrongBranch()")
        rejected["duplicateFrame"] = lab.receipts[-1]["gas"]
        check(
            lab.call(NAME, "head") == blob(states[344]["root"]),
            "head changed after duplicate",
        )
        ok = [r for r in lab.receipts if r["accepted"]]
        check(len(ok) == 348 and len(lab.receipts) == 351, "different receipt count")
        return {
            "verifierVersion": 20,
            "profileSha256": PROFILE,
            "closedSha256": CLOSED,
            "blocksSha256": BLOCKS,
            "bootstrap": "0x" + PIN.hex(),
            "dailyItemSha256": sha256(item).hexdigest(),
            "blocks": len(frames),
            "rosterWeights": [
                sum(entry[6] for entry in entries) for entries in lists.values()
            ],
            "absentEpoch40": absent,
            "matchedObservations": len(finals),
            "comparedFinalityValues": checked,
            "verifiedRealizationProofs": verified,
            "checkpoints": checkpoints,
            "acceptedReceipts": len(ok),
            "acceptedGas": sum(r["gas"] for r in ok),
            "refusalGas": rejected,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sealed", type=Path)
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument(
        "--build", type=Path, help="fresh directory outside the repository"
    )
    destination.add_argument(
        "--artifacts", type=Path, help="existing full reader work/foundry-out directory"
    )
    args = parser.parse_args()
    if args.build is not None:
        # Leave stdout exclusively for the report. Forge inherits the same
        # hidden console and the build log goes to the caller's stderr.
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                (
                    "from pathlib import Path; import sys; from research.r20_native.compare_day2 import compile_reader;"
                    " compile_reader(Path(sys.argv[1]), Path(sys.argv[2]))"
                ),
                str(args.sealed),
                str(args.build),
            ],
            stdin=subprocess.DEVNULL,
            stdout=sys.stderr,
            check=True,
        )
        args.artifacts = args.build / "work" / "foundry-out"
    report = compare(args.sealed, args.artifacts)
    print(json.dumps(report, sort_keys=True))
