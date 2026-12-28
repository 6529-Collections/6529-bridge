"""Derive the full preparation list from the sealed Y prefix 80 minutes before midnight."""

import argparse
import shutil
from pathlib import Path
from time import perf_counter, process_time

from reader.codec import check
from research.stock_index import Pin
from research.stock_recovery.builder import Builder
from research.stock_recovery.run import prior
from research.stock_refresh.producer import (
    DAYS,
    ROUTE,
    START,
    digest,
    encode_file,
    marker,
)
from research.stock_refresh.replay import BUILD_SECONDS, MIDNIGHT
from research.stock_tail.__main__ import write
from research.stock_windows import Reader, plan
from research.stock_windows.select import FIRST

CUT = Pin(1051040, "25616b98caa435eed3ff159a04a6854223b49933becaa0c5e73be61b174b57dc")
PRELUDE = MIDNIGHT - (START - CUT.slot) * 30


def prepare(public, output):
    check(
        not output.exists()
        and not output.is_relative_to(public)
        and not output.is_relative_to(Path(__file__).resolve().parents[2]),
        "fresh external directory required",
    )
    check(shutil.disk_usage(output.parent).free > 19.75 * 2**30, "disk reserve")
    work = output / str(CUT.slot)
    work.mkdir(parents=True)
    before, cpu = perf_counter(), process_time()
    source = Reader.open(public, CUT)
    builder = Builder(source)
    scanned = perf_counter()
    route = plan(source, DAYS)
    check(
        source.index.height == CUT.slot
        and not route["stop"]
        and len(route["handover"]) == DAYS
        and digest(route) == ROUTE,
        "preparations unavailable at this time",
    )
    planned = perf_counter()
    rows = []
    for i, item in enumerate(route["handover"]):
        check(
            item["day"] == FIRST + i and item["supportSlot"] <= CUT.slot,
            "unsupported future authority",
        )
        rows.append(
            encode_file(
                work, f"prepare-{i}.bin", builder, item, prior(route, i, builder.start)
            )
        )
    report = {
        "slot": CUT.slot,
        "sha256": CUT.tip_sha256,
        "route": ROUTE,
        "origins": [marker(route, i, builder.start) for i in range(DAYS + 1)],
        "preparations": rows,
        "start": PRELUDE,
        "scanMs": round((scanned - before) * 1000),
        "planMs": round((planned - scanned) * 1000),
        "generationMs": round((perf_counter() - planned) * 1000),
        "cpuMs": round((process_time() - cpu) * 1000),
    }
    write(work / "all.json", report)
    elapsed = round((perf_counter() - before) * 1000)
    write(output / "elapsed.json", {"elapsedMs": elapsed})
    print(
        CUT.slot,
        "complete",
        len(rows),
        "latest support",
        rows[-1]["selection"]["supportSlot"],
        "wall ms",
        elapsed,
        flush=True,
    )
    check(elapsed <= BUILD_SECONDS * 1000, "build exceeded reserved time")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.public.resolve(strict=True), args.output.resolve())
