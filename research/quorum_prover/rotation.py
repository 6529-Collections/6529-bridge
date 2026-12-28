"""Reproduce Trial 03 with the unchanged Trial 02b arithmetic verifier.

Run python -B -m research.quorum_prover.rotation APP after building APP
with research.quorum_prover. This writes APP/rotation/{552,576,584,592}.
The first proof stops at 575. The second adds the old vote carried at
576. Both use the old roster. Only the last two use the new roster.
"""

import argparse
import os
from hashlib import sha256
from pathlib import Path
from shutil import copy, copytree
from struct import pack
from tempfile import TemporaryDirectory

from eth_abi import decode, encode

from .__main__ import PROFILES, prove
from .fixture import ENTRY, LINK, SUFFIX, fixture, record, tallies
from .prepare import HERE, check

DAY = "(uint32,bytes32,(bytes32,uint64,uint64,bytes[3])[])"
SETUP = f"({DAY},bytes32[],{ENTRY}[],bytes,bytes)"
CROSS = f"(bytes32,{SETUP},{SUFFIX},{LINK})"
DIGESTS = {
    552: "98612ba6615935d5fc4ae8c29136dbdbd3fd0e932b616fe0334f4f2348e0fcfe",
    576: "1c6fa2b8b483b42f08ee77bc43054e7d21655f49b6c952e74f57aecd5a51e8bd",
    584: "5db0795405ed4d9e6f6209efaff0a57be50a7562a721c4b70cca905b2863dc98",
    592: "6d9e5fa54ca92331c72b201aebccfcc56caa5e7b076743fcd8bb789cf9484153",
}


def credit(frame, weights, seen):
    if not frame[6]:
        return 0, 0
    i = frame[5]
    check(i < len(weights) and not (seen & (1 << i)), "unknown or repeated voter")
    return 1 << i, weights[i]


def words(setup, link, epoch, carry=None):
    selected, parent, _, _, proofs, _, frames = link
    end = epoch * 8
    check(selected[0][2] == end and parent[0][2] == end + 15, "checkpoint heights")
    day, roster, grants = setup[0]
    check(
        day == 20746 + end // 288 and roster == parent[0][11] == selected[0][11],
        "duty day",
    )
    rows = setup[2]
    count = 6 if epoch == 69 else 5
    check(
        len(rows) == len(grants) == count and len(frames) == (8 if epoch == 69 else 9),
        "window",
    )
    check(
        all(
            row[1] and not row[2] and row[3] == grant[0] and row[6] > 0
            for row, grant in zip(rows, grants, strict=True)
        ),
        "active roster",
    )
    weights = [row[6] for row in rows]
    masks = []
    for i in range(2):
        value = record(proofs[1 + i], pack(">HQ", 0xC19, epoch + i), 9)
        check(
            value[:8] == bytes.fromhex("0c19000100000001") and value[8] < 1 << count,
            "mask",
        )
        masks.append(value[8])

    previous, current = tallies(proofs[0])
    check(
        all(frame[0][2] == end + 16 + i for i, frame in enumerate(frames)), "slot gap"
    )
    # At T the entering vote belongs to the preceding epoch. Its own duty
    # checks stay on the bridge. Neither mask from the parent can change.
    _, extra = credit(frames[0], weights, masks[1])
    check(tallies(frames[0][-1]) == (current + extra, 0), "incoming carry")
    timely = before = 0
    for frame in frames[1:8]:
        bit, amount = credit(frame, weights, timely)
        timely |= bit
        before += amount
        check(tallies(frame[-1]) == (current + extra, before), "prefix tally")

    terminal = carry if epoch == 69 else frames[8]
    late, after = 0, before
    if terminal is not None:
        check(terminal[0][2] == end + 24, "terminal height")
        late, amount = credit(terminal, weights, timely)
        after += amount
        check(tallies(terminal[-1]) == (after, 0), "outgoing carry")
    # Only real seats may earn credit. The last weight is zero on day two.
    padded = weights + [0] * (6 - count)
    total = sum(weights)
    return [
        *padded,
        total,
        total,
        0,
        *masks,
        timely,
        late,
        previous,
        current,
        before,
        after,
    ]


def windows():
    day1 = fixture(
        "day1-03.abi",
        "9526b756e785fea2d57a46482ccadcdeb05cf72a8b63e0fc682ca622b57b5a28",
    )
    day2 = fixture(
        "day2-03.abi",
        "e80ad2d53122644eccfbedcd1c612dcc80a63135ebc75564fc9dfbee7dc43565",
    )
    data = fixture(
        "links-03.abi",
        "f2cba2f4dd75f01dc772b6f16a9094820f539a8f01c43b5e1d8aa785ca4146fc",
    )
    starts, ends, parts = decode(["uint64[]", "uint64[]", "bytes[]"], data)
    check(starts == (264, 552, 584) and ends == (69, 73, 74), "rotation order")
    check([part[0] for part in parts] == [1, 2, 3], "link tags")
    (first,) = decode([SETUP], day1)
    (old,) = decode([LINK], parts[0][1:])
    ((_, second, carry, new),) = decode([CROSS], parts[1][1:])
    (last,) = decode([LINK], parts[2][1:])
    check(encode([SETUP], [second]) == day2, "incoming enrollment")
    return {
        552: words(first, old, 69),
        576: words(first, old, 69, carry),
        584: words(second, new, 73),
        592: words(second, last, 74),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "app", type=Path, help="trusted local build of the Trial 02b prover"
    )
    app = parser.parse_args().app.resolve()
    check(not app.is_relative_to(HERE.parents[1]), "use an external build")
    log_rows, name, _, digest = PROFILES["tiny"]
    check(
        sha256((app / "sol/src/generated" / (name + ".sol")).read_bytes()).hexdigest()
        == digest,
        "different 64-row verifier",
    )
    output = app / "rotation"
    check(not output.exists(), "rotation output already exists")
    with TemporaryDirectory(dir=app) as tmp:
        scratch = Path(tmp)
        binary = "p3sv-prover.exe" if os.name == "nt" else "p3sv-prover"
        for path in ("target/release/" + binary, "scripts/p3wire.py"):
            (scratch / path).parent.mkdir(parents=True)
            copy(app / path, scratch / path)
        for height, public in windows().items():
            prove(scratch, "rotation/" + str(height), log_rows, public, DIGESTS[height])
        copytree(scratch / "rotation", output)


if __name__ == "__main__":
    main()
