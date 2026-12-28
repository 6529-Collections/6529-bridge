"""Qualify both compact link schedules offline against the sealed source records."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import hx
from reader.codec import check
from research.r20.model import commitment
from research.r20_compact.replay import evidence
from research.r20_compact.source import make_link
from research.r20_native.source import describe
from research.r20_turn64 import source as control

from .source import CLOCK, FIRST, FIXES, POSTS, eligibility, load, pins


# From the independently retained turn-64e V25 EVM summary, offsets 8 and 16.
CONTROL = (
    "dbb106d848a90a7cfa020fa66810d0e267c378956b32d75e0ac32beb5d640995",
    "1708e48d349393d563ff76edf676f18d61ff7d337149009b7883a9188d695710",
)


def predicted(frames, row, version):
    """Reconstruct a possible observation preimage without accepting the link."""
    slot = row["slot"]
    frame = frames[slot - 1]
    _, root, sr, _ = describe(frame)
    state = frame[1]
    selected = (
        state[0], root, sr, state[4], slot, state[2], state[3],
        state[1], state[16], state[11], describe(frames[slot + 15])[1], version,
    )
    value = commitment((selected, slot + 16, slot + 23, state[11]))
    return {
        **{k: row[k] for k in ("slot", "root", "t", "last", "roster")},
        "digest": row["linkKeccak"],
        "tally": [row["stake"], row["total"], row["total"], 0],
        "observed": hx(value),
    }


def fingerprint(items):
    return sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()


def qualify(directory, seats):
    expected = pins(seats)
    archive = load(directory)
    check(
        archive.pin.hex() == expected["bootstrap"]
        and len(archive.rows[FIRST]) == seats,
        "unexpected archive",
    )
    updates = {}

    def advance(old, slot):
        if (old, slot) not in updates:
            link = make_link(
                CLOCK,
                archive.rows,
                archive.frames,
                archive.paths,
                old,
                slot,
                installed=True,
            )
            root = hx(describe(archive.frames[slot - 1])[1])
            check(
                archive.final[slot // 8] == (slot + 16, root),
                "different finalization",
            )
            report = eligibility(link, archive.rows)
            if seats == 64:
                check(
                    report == control.eligibility(link, archive.rows),
                    "64-seat mismatch",
                )
            total = sum(r[-1] for r in archive.rows[FIRST + slot // 288])
            check(3 * report["stake"] > 2 * total, "insufficient active stake")
            encoded = evidence(link)
            updates[old, slot] = {
                "from": old,
                "slot": slot,
                "root": root,
                "observed": slot + 16,
                "t": hx(describe(link[-1][0])[1]),
                "last": hx(describe(link[-1][-1])[1]),
                "roster": hx(link[0][1][11]),
                "through": slot + 23,
                "total": total,
                "linkBytes": len(encoded),
                "linkKeccak": hx(keccak(encoded)),
                **report,
            }
        return updates[old, slot]

    common, old = [], 0
    for i in range(19):
        slot = i * 288 + 264
        common.append(advance(old, slot))
        old = slot
    routes, predictions = [], []
    for index, posts in enumerate(POSTS):
        cursor = old
        route = []
        for fix, after in zip(FIXES, posts, strict=True):
            route.extend((advance(cursor, fix), advance(fix, after)))
            cursor = after
        routes.append(route)
        sequence = common + route
        if seats == 64:
            previous = [predicted(archive.frames, r, 25) for r in sequence]
            check(fingerprint(previous) == CONTROL[index], "different V25 history")
        history = [predicted(archive.frames, r, 28) for r in sequence]
        predictions.append(
            {
                "posts": posts,
                "historyHash": fingerprint(history),
                "tallyHash": fingerprint([r["tally"] for r in history]),
                "linkHash": fingerprint([r["digest"] for r in history]),
            }
        )
    return {
        "seats": seats,
        "pins": expected,
        "blocks": len(archive.frames),
        "records": len(archive.final),
        "plans": archive.plans,
        "common": common,
        "routes": routes,
        "predictedV28": predictions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seats", type=int, required=True, choices=(64, 256))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    check(
        not output.is_relative_to(args.directory.resolve(strict=True))
        and not output.is_relative_to(Path(__file__).resolve().parents[2])
        and not output.exists(),
        "choose a fresh output outside the archive and repository",
    )
    result = qualify(args.directory, args.seats)
    with output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")
    print(args.seats, "seats", result["blocks"], "blocks", result["records"], "records")
    for predictions in result["predictedV28"]:
        print(predictions)
    for route in result["routes"]:
        for row in route:
            print(row["slot"], row["stake"], row["total"], row["accountOrder"])


if __name__ == "__main__":
    main()
