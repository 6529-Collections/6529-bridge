"""Rebuild only the accepted-checkpoint ancestry for each possible predecessor."""

import argparse
import json
import shutil
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.stock_index import Pin
from research.stock_recovery.builder import Builder, encode_link
from research.stock_recovery.run import prior
from research.stock_refresh.producer import (
    DAYS,
    EXPECTED,
    ROUTE,
    SLOTS,
    START,
    digest,
    sealed,
)
from research.stock_windows import Reader, plan, terminal
from tools.r19.compact import hx

LATER = Pin(1054152, "cdfc80d74a29f79241d8c781b0700575448901aad56fe50e94af13ad7b5b4e2c")
A, B, C = EXPECTED
D = (START + 2616) // 8
STEPS = {A: (0,), B: (0, A), C: (0, A, B), D: (0, C)}


def directory(work, *inputs):
    check(
        not work.exists()
        and not work.is_relative_to(Path(__file__).resolve().parents[2])
        and not any(work.is_relative_to(p) for p in inputs)
        and shutil.disk_usage(work.parent).free > 19.75 * 2**30,
        "expected a fresh external directory",
    )
    work.mkdir()


def write(path, obj):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(obj, stream, indent=2, sort_keys=True)
        stream.write("\n")


def prepare(public, work):
    directory(work, public)
    reader = Reader.open(public, LATER, earlier=[sealed(s) for s in SLOTS])
    reader.row = lru_cache(maxsize=16384)(reader._row)
    builder = Builder(reader)
    route = plan(reader, DAYS)
    check(
        route["stop"] is None
        and len(route["handover"]) == DAYS
        and digest(route) == ROUTE,
        "different prepared authority",
    )
    origin = prior(route, DAYS, builder.start)
    out = {
        "pin": LATER.tip_sha256,
        "route": ROUTE,
        "genesis": hx(reader.start[2]),
        "origin": [hx(origin[0]), *origin[1:]],
        "items": {},
    }
    for epoch, accepted in STEPS.items():
        selected = terminal(reader, route, epoch=epoch)
        check(
            selected["slot"] == epoch * 8
            and selected["frames"] == 9
            and selected["support"] == epoch * 8 + 24,
            "different signed window",
        )
        item = {"selection": selected, "links": {}}
        out["items"][str(epoch)] = item
        for old in accepted:
            height = old * 8
            link = builder.link(selected, origin, accepted=height)
            data = encode_link(link)
            path = link[2][0]
            root = (
                out["items"][str(old)]["selection"]["root"] if old else out["genesis"]
            )
            check(
                path[:2] == b"\x01\x01"
                and hx(path[34:66]) == root
                and hx(link[-1][34:66]) == hx(origin[0]),
                "different successor context",
            )
            checksum = sha256(data).hexdigest()
            if not old:
                baseline = link
                if epoch in EXPECTED:
                    check(checksum == EXPECTED[epoch], "different observed input")
            else:
                check(
                    link[:2] == baseline[:2]
                    and link[2][1] == baseline[2][1]
                    and link[3:] == baseline[3:]
                    and link[2][0] != baseline[2][0],
                    "changed evidence",
                )
            with (work / f"{old}-{epoch}.bin").open("xb") as stream:
                stream.write(data)
            item["links"][str(old)] = {
                "sha256": checksum,
                "length": len(data),
                "accepted": root,
                "ancestry": sha256(path).hexdigest(),
                "origin": sha256(link[-1]).hexdigest(),
            }
            print(old, epoch, len(data), checksum, flush=True)
    write(work / "inputs.json", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.public.resolve(strict=True), args.output.resolve())
