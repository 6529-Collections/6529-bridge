"""Compare a closed long native archive with full signed replay. No receiver is deployed here."""

import argparse
import json
import shutil
import sys
from pathlib import Path

from eth_abi import decode

from reader.codec import blob, check, parse
from tools.r19.daily_cost import chain
from tools.r19.native_relay import FFG
from tools.r19.shs_cost import Lab

from . import action, signed
from .compare_day2 import _finality, _point
from .replay import NAME, ZERO


def _controls(profile, rows):
    """Change only metadata copies. No signatures or source blocks are created."""
    count = 0
    for i, row in enumerate(rows):
        changes = {
            "index": 1,
            "feePaid": str(int(row["feePaid"]) + 1),
            "ruUsed": row["ruUsed"] + 1,
            "code": row["code"] ^ 1,
            "detail": row["detail"] ^ 1,
        }
        for key in (
            "txId",
            "resultCE",
            "sigCE",
            "txLeaf",
            "resultLeaf",
            "txSectionRoot",
            "resultsRoot",
        ):
            changes[key] = rows[i - 1][key]
        for key, value in changes.items():
            altered = [*rows[:i], {**row, key: value}, *rows[i + 1 :]]
            try:
                action._transactions(profile, altered)
            except ValueError:
                count += 1
            else:
                raise ValueError(f"accepted altered transaction field {key}")
    return count


def compare(directory, closed, blocks, artifacts, *, receipts=None):
    if receipts is not None:
        receipts = Path(receipts).resolve()
        check(
            not receipts.exists()
            and not receipts.is_relative_to(Path(__file__).resolve().parents[2])
            and not receipts.is_relative_to(Path(directory).resolve())
            and shutil.disk_usage(receipts.parent).free > 19 * 2**30,
            "use a fresh external receipt path",
        )
    directory = Path(directory).resolve(strict=True)
    source = action.load(directory, action.PROFILE, closed, blocks, action.PIN)
    clock, pin, initial, lists, frames, openings = source
    hashes = parse(signed._read(directory, "CLOSED.json", closed))["sha256"]
    states_end = (frames[-1][1][3] - initial[-1][3]) // clock.slot_ms
    states = action._state_rows(
        signed._read(directory, "history/states.json", hashes["history/states.json"]),
        states_end,
    )
    print(
        "Imported",
        len(frames),
        "blocks and",
        len(openings),
        "opening sets",
        file=sys.stderr,
        flush=True,
    )
    controls = _controls(
        parse(signed._read(directory, "profile.json", action.PROFILE)),
        frames.transactions,
    )
    stops = {row["height"] for row in states if row["slot"] in openings}
    stops.update(tx["height"] for tx in frames.transactions)
    matched = 0

    class Comparison(Lab):
        def push(self, name, method, *args, **kwargs):
            nonlocal matched
            reply = super().push(name, method, *args, **kwargs)
            if method == "relay" and not kwargs.get("refused"):
                height = args[0][-1][1][2]
                self.receipts[-1].update(first=args[0][0][1][2], last=height)
                row = states[height]
                slot = row["slot"]
                (state,) = decode([FFG], self.call(NAME, "finality"))
                check(
                    state[2] == _point(row["justified"])
                    and state[3] == _point(row["finalized"])
                    and self.call(NAME, "mix") == blob(row["randaoMix"]),
                    f"wrong replay at slot {slot}",
                )
                group = openings.get(slot, {})
                if "0x0c1a" in group:
                    check(
                        state == _finality(group["0x0c1a"]),
                        f"different finality value at slot {slot}",
                    )
                    matched += 1
                if slot % clock.slots == 0 or slot >= 5736:
                    print(
                        slot,
                        "J",
                        state[2][0],
                        "F",
                        state[3][0],
                        "weights",
                        *state[4:6],
                        file=sys.stderr,
                        flush=True,
                    )
            return reply

    with chain() as rpc:
        lab = Comparison(rpc, Path(artifacts).resolve(strict=True))
        result = action.install(lab, source, stops=stops)
        observations = result["observations"]
        check(
            matched
            == sum("0x0c1a" in group for slot, group in openings.items() if slot),
            "incomplete finality comparison",
        )
        roster_totals = []
        for day, rows in lists.items():
            root, n, w, x, f = decode(
                ["bytes32", "uint256", "uint64", "uint64", "uint64"],
                lab.call(NAME, "roster", day),
            )
            check(
                root == lab.call(NAME, "authorized", day) != ZERO
                and n == len(rows)
                and w == sum(r[6] for r in rows)
                and x == sum(r[6] for r in rows if r[1])
                and f == sum(r[6] for r in rows if r[2]),
                "different roster totals",
            )
            roster_totals.append((w, x, f))
        for row in frames.transactions:
            check(
                result["heads"][row["height"]][1] == blob(row["root"]),
                "different recorded transaction block",
            )
        records = lab.receipts
        check(all(r["accepted"] for r in records), "unexpected refusal")
        accepted = sum(r["gas"] for r in records)
        lab.push(NAME, "relay", frames[-1:], seat=2, refused="WrongBranch()")
        check(
            lab.call(NAME, "head") == result["heads"][len(frames)][1],
            "changed head after duplicate",
        )
        check(
            matched
            == sum("0x0c1a" in group for slot, group in openings.items() if slot),
            "refused input changed the comparison count",
        )
        report = {
            "profileSha256": action.PROFILE,
            "bootstrap": "0x" + pin.hex(),
            "closedSha256": closed,
            "blocksSha256": blocks,
            "frames": len(frames),
            "openingGroups": len(openings),
            "observed": len(observations),
            "comparedFinality": matched,
            "verifiedRealizations": len(result["verifiedRealizations"]),
            "transitions": len(result["authorizations"]),
            "previousListSupport": [
                value[2] for value in result["authorizations"].values()
            ],
            "rosterWxf": roster_totals,
            "selected": {
                epoch: obs[1] for epoch, obs in observations.items() if epoch >= 717
            },
            "acceptedReceipts": len(records) - 1,
            "gas": accepted,
            "refusalGas": records[-1]["gas"],
            "peakGas": max(r["gas"] for r in records[:-1]),
            "peakBytes": max(r["size"] for r in records[:-1]),
            "rejectedMetadataChanges": controls,
            "totalFeePaid": str(
                sum(int(row["feePaid"]) for row in frames.transactions)
            ),
            "transactionResults": [
                {
                    k: row[k]
                    for k in (
                        "slot",
                        "operation",
                        "nonce",
                        "code",
                        "detail",
                        "feePaid",
                        "ruUsed",
                    )
                }
                for row in frames.transactions
            ],
        }
        if receipts is not None:
            # Keep decoded receipt metadata and native heights, never the raw block payloads.
            with receipts.open("x", encoding="utf-8") as stream:
                json.dump(
                    {"summary": report, "receipts": records},
                    stream,
                    sort_keys=True,
                    indent=2,
                )
                stream.write("\n")
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sealed", type=Path)
    parser.add_argument("closed_sha256")
    parser.add_argument("blocks_sha256")
    parser.add_argument("artifacts", type=Path)
    parser.add_argument(
        "--receipts",
        type=Path,
        help="fresh external JSON report and individual receipt metadata",
    )
    args = parser.parse_args()
    report = compare(
        args.sealed,
        args.closed_sha256,
        args.blocks_sha256,
        args.artifacts,
        receipts=args.receipts,
    )
    print(json.dumps(report, sort_keys=True))
