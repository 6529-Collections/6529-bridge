"""Qualify both compact link schedules offline against the sealed source records."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import hx
from reader.codec import check, u
from research.r20_compact.replay import evidence
from research.r20_compact.source import make_link
from research.r20_native.source import describe
from research.r20_wide_input import source as control
from research.r20_wide_input.__main__ import fingerprint, predicted

from .source import CLOCK, FIRST, FIXES, POSTS, account_order, eligibility, load, pins

# Byte-for-byte comparison to the entire V28 qualification, covering both routes.
CONTROL = "6be8cb74dfd5994621ecddcec9f4093581bd4c344429fcf850e26e7c3b4f0b45"


def hashes(posts, history):
    return {
        "posts": posts,
        "historyHash": fingerprint(history),
        "tallyHash": fingerprint([r["tally"] for r in history]),
        "linkHash": fingerprint([r["digest"] for r in history]),
    }


def account_digest(rows):
    return hx(keccak(b"".join(u(i, 2) for i in account_order(rows))))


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
            if seats == 256:
                check(
                    report == control.eligibility(link, archive.rows),
                    "256-seat mismatch",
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
    routes, predictions, previous = [], [], []
    for posts in POSTS:
        cursor = old
        route = []
        for fix, after in zip(FIXES, posts, strict=True):
            route.extend((advance(cursor, fix), advance(fix, after)))
            cursor = after
        routes.append(route)
        sequence = common + route
        if seats == 256:
            previous.append(
                hashes(posts, [predicted(archive.frames, r, 28) for r in sequence])
            )
        history = [predicted(archive.frames, r, 29) for r in sequence]
        predictions.append(dict(hashes(posts, history), history=history))
    result = {
        "seats": seats,
        "pins": expected,
        "blocks": len(archive.frames),
        "records": len(archive.final),
        "plans": archive.plans,
        "common": common,
        "routes": routes,
    }
    if seats == 256:
        snapshot = dict(result, predictedV28=previous)
        raw = json.dumps(snapshot, sort_keys=True, indent=2) + "\n"
        check(sha256(raw.encode()).hexdigest() == CONTROL, "different V28 history")
        result["controlV28"] = CONTROL
    result["accountOrderKeccak"] = {
        day: account_digest(rows) for day, rows in archive.rows.items()
    }
    result["predictedV29"] = predictions
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seats", type=int, required=True, choices=(256, 1024))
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
    for predictions in result["predictedV29"]:
        print({k: v for k, v in predictions.items() if k != "history"})
    for route in result["routes"]:
        for row in route:
            print(row["slot"], row["stake"], row["total"], row["accountOrder"])


if __name__ == "__main__":
    main()
