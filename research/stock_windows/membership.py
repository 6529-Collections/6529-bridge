"""Audit the day-13 roster and the three overlapping proposer windows in a sealed replay."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from identity.verify import member
from reader.codec import check
from research.stock_index import Pin
from research.stock_recovery.builder import Builder, encode_link
from tools.r19.compact import hx
from tools.r19.sepolia import raw

from . import Reader
from .select import DAY, EPOCHS, FIRST

DAYS = 13


def key_indices(roster):
    return {entry["keyId"]: i for i, entry in enumerate(roster["entries"])}


def remap(previous, current, bits):
    """Participation follows the key identifier even when a surviving key changes position."""
    new = key_indices(current)
    old = key_indices(previous)
    check(
        type(bits) is int and 0 <= bits < 1 << len(old),
        "bitmap outside historical roster",
    )
    return sum(1 << new[k] for k, i in old.items() if k in new and bits >> i & 1)


def masks(observations):
    check(len(observations) == 6, "need T-7 through T-2")
    return [a | b | c | d for a, b, c, d in (observations[i : i + 4] for i in range(3))]


def evidence(reader, selected, parent_proofs):
    """Verify positive StateProof v1 openings. This focused fixture expects no absences."""
    p = reader.row(selected["parent"])
    state = raw(p["state"])
    words = tuple(state[i : i + 32] for i in range(0, len(state), 32))

    def value(position, key):
        return member(hx(parent_proofs[position]), raw(p["fieldsHash"]), words, key)

    current = reader.lists[p["day"]]
    t = selected["targetEpoch"]
    ffg = value(0, bytes.fromhex("0c1a"))
    check(
        len(ffg) == 145 and int.from_bytes(ffg[-8:], "big") <= t - 7,
        "missing full window",
    )
    rows = []
    for epoch, i in zip(range(t - 7, t - 1), (9, 10, 11, 12, 13, 7), strict=True):
        roster = reader.lists[FIRST + epoch // EPOCHS]
        bitmap = value(i, bytes.fromhex("0c19") + epoch.to_bytes(8, "big"))
        check(
            len(bitmap) == 5 and bitmap[:4] == b"\0\0\0\1",
            "expected one-byte native participation",
        )
        rows.append(
            {
                "epoch": epoch,
                "day": roster["day"],
                "bits": bitmap[4],
                "mapped": remap(roster, current, bitmap[4]),
            }
        )
    check(len({r["day"] for r in rows}) == 2, "expected an actual cross-day window")
    windows = masks([r["mapped"] for r in rows])
    return {
        "parent": p["root"],
        "observations": rows,
        "windows": windows,
        "eligibleWeight": [
            sum(e["weight"] for i, e in enumerate(current["entries"]) if mask >> i & 1)
            for mask in windows
        ],
    }


def summary(r):
    return {
        **{k: r[k] for k in ("day", "root", "flags", "w", "x", "f")},
        "entries": len(r["entries"]),
        "active": sum(e["active"] for e in r["entries"]),
    }


def compare(reader):
    builder = Builder(reader)
    route, end = builder.route(DAYS, epoch=DAYS * EPOCHS)
    last = route["handover"][-1]
    check(end["slot"] == DAYS * DAY, "expected midnight publication")
    origin = (raw(last["root"]), last["height"], last["epoch"])
    link = builder.link(end, origin)
    prior, current = [reader.lists[end["day"] - i] for i in (1, 0)]
    retired = reader.index.tip["retiredKeyId"]
    old, new = key_indices(prior), key_indices(current)
    check(
        last["next"] == current["root"] == end["roster"]
        and last["roster"] == prior["root"]
        and last["supportSlot"] < DAYS * DAY <= end["slot"],
        "handover rule",
    )
    check(
        len(old) == 6
        and retired in old
        and not prior["entries"][old[retired]]["active"],
        "expected inactive key before handover",
    )
    change = end["rosterChange"]
    if reader.profile["name"] == "stock6529z":
        check(
            len(new) == 5 and change["removed"] == [retired] and not change["added"],
            "expected exact retired-key removal",
        )
    else:
        check(
            reader.profile["name"] == "stock6529y"
            and prior["flags"] == current["flags"] == 2
            and new == old,
            "expected retained set",
        )
    check(
        current["x"] == prior["x"] == 5 and not change["updated"],
        "wrong surviving active weight",
    )
    handover = {
        k: last[k]
        for k in ("height", "epoch", "targetEpoch", "supportEpoch", "root", "weight")
    }
    day = {
        k: end[k]
        for k in (
            "height",
            "epoch",
            "targetEpoch",
            "supportEpoch",
            "root",
            "participants",
            "weight",
        )
    }
    windows = evidence(reader, end, link[4])
    # This comparison expects the unchanged set of five active IDs in all three windows.
    active = sum(1 << i for i, e in enumerate(current["entries"]) if e["active"])
    check(
        active.bit_count() == 5 and windows["windows"] == [active] * 3,
        "different proposer eligibility",
    )
    return {
        "name": reader.profile["name"],
        "tip": reader.index.pin.tip_sha256,
        "start": hx(reader.start[2]),
        "prior": summary(prior),
        "current": summary(current),
        "handover": handover,
        "publication": day,
        "retired": retired,
        "oldToNew": [new.get(key) for key in old],
        "proofSha256": sha256(encode_link(link)).hexdigest(),
        "participation": windows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("tip_sha256")
    parser.add_argument("--profile", choices=("y", "z"), required=True)
    args = parser.parse_args()
    pin = Pin(DAYS * DAY + 72, args.tip_sha256, profile=args.profile)
    result = compare(Reader.open(args.directory, pin, profile=args.profile))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
