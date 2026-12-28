"""Exercise V29's isolated roster library on a pinned origin without any RPC."""

import argparse
import os
import subprocess
from pathlib import Path

from reader.codec import check
from research.r20_large_input.source import ordered, preflight
from research.r20_list import parse_list
from research.r20_small64.build import load

from . import payload, transform

SOURCES = {
    "foundry.toml": "e1d04366f729619f2617a0a503f8cac707f96a6843238e7fb749efae9b970161",
    "test/r19/CheckpointBls.sol": "91c86f574d16e8a95a7cd340658b902357c00a31ca47a3135ec615325911dc0a",
    "test/r19/native/R20Roster.sol": "59f627f254c11cddcb218afd0f6678915ac2ff2dc2c1dfe882d9d06640f2c6f8",
}


def run(source, archive, work, n):
    profile, initial, _ = preflight(archive, n)
    rows, native = ordered(profile["firstRoster"], n)
    check(native.root == initial[-1][11], "unauthenticated fixture")
    # A 33-row prefix exercises the odd-tail rule in this library only.
    prefix = (33).to_bytes(4, "big") + b"".join(
        kid + pub + account + w.to_bytes(8, "big") + bytes([first, active])
        for account, active, first, kid, pub, _, w in rows[:33]
    )
    odd = parse_list(20746, prefix)
    check(not any(work.is_relative_to(r.resolve()) for r in
                  (transform.HERE.parents[1], source, archive)), "separate scratch")
    work.mkdir()
    tmp = work / "temp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp))
    fixture = work / "fixtures"
    fixture.mkdir()
    for key, data in {
        "pairs": payload.pairs(rows),
        "odd-order": payload.order(rows[:33]),
        "order": payload.order(rows),
        "weights": payload.weights(rows),
        "stages": b"".join(payload.pages(rows)),
        "expected": payload.page_data(rows)[1:],
    }.items():
        (fixture / key).write_bytes(data)
    for path, pin in SOURCES.items():
        target = work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        data = load(source / path, pin)
        if path.endswith("/R20Roster.sol"):
            data = transform.roster(data.decode()).encode()
        target.write_bytes(data)
    test = transform.include("Edges")
    for key, value in {
        "N_ROOT": "0x" + native.root.hex(),
        "ODD_ROOT": "0x" + odd.root.hex(),
        "N_PAIRS": "0x" + payload.identity(rows).hex(),
        "N_SEATS": str(n),
        "N_SUM": str(native.w),
    }.items():
        test = test.replace(key, value)
    (work / "test/RosterEdges.t.sol").write_bytes(test.encode())
    subprocess.run(
        ["forge", "test", "--offline", "-j", "2", "--fuzz-seed", "0x6529",
         "--match-contract", "RosterEdges", "-vv"],
        cwd=work, stdin=subprocess.DEVNULL, check=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lab", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--seats", type=int, choices=(256,1024), default=256)
    args = parser.parse_args()
    run(args.lab, args.archive, args.work.resolve(), args.seats)
