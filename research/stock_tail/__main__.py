"""Select a same-day publication at each fixed Y seal. No network or execution."""

import argparse
import json
import shutil
from hashlib import sha256
from pathlib import Path
from time import perf_counter

from reader.codec import check
from research.stock_recovery.builder import encode_link
from research.stock_recovery.run import prior
from research.stock_refresh.producer import (
    DAYS,
    EXPECTED,
    ROUTE,
    START,
    choose,
    digest,
    marker,
    sealed,
)
from research.stock_windows import plan

from . import Cache, TailBuilder


def timed(a, b):
    return round((b - a) * 1000, 3)


def write(path, obj):
    with path.open("x", encoding="utf8", newline="\n") as out:
        json.dump(obj, out, indent=2, sort_keys=True)
        out.write("\n")


def offer(cache, output, started):
    scan = perf_counter()
    source = cache.source
    index = source.index
    slot = index.pin.slot
    check(
        index.height == slot == max(source._manifest)
        and max(source.records) == index.tip["finalizedEpoch"],
        "wrong end",
    )
    route = plan(source, DAYS)
    check(
        not route["stop"] and len(route["handover"]) == DAYS and digest(route) == ROUTE,
        "different prior authority",
    )
    selection, decisions = choose(source, route)
    planned = perf_counter()
    check((selection is None) == (slot == START), "unexpected publication")
    encoded = None
    proposal = None
    if selection is not None:
        builder = TailBuilder(source, cache.names)
        origin = prior(route, DAYS, builder.start)
        link = builder.link(selection, origin, accepted=0)
        encoded = encode_link(link)
        checksum = sha256(encoded).hexdigest()
        check(
            selection["supportSlot"] == slot
            and selection["frames"] == len(link[6]) == 9
            and selection["epoch"] == (slot - 24) // 8
            and checksum == EXPECTED[selection["epoch"]],
            "different terminal input",
        )
        proposal = {
            "sha256": checksum,
            "length": len(encoded),
            "selection": selection,
            "acceptedPath": sha256(link[2][0]).hexdigest(),
            "rosterPath": sha256(link[-1]).hexdigest(),
        }
    work = output / str(slot)
    work.mkdir()
    if encoded is not None:
        with (work / "advance.bin").open("xb") as out:
            out.write(encoded)
    written = perf_counter()
    report = {
        "tip": slot,
        "pin": index.pin.tip_sha256,
        "route": digest(route),
        "origin": marker(route, DAYS, source.start),
        "finalized": max(source.records),
        "choices": decisions,
        "proposal": proposal,
        "checked": {key: state.hexdigest() for key, state in cache.hashes.items()},
        "counts": {
            "records": len(source.records),
            "rows": len(source._manifest),
            "openings": len(cache.names),
        },
        "timesMs": {
            "scan": timed(started, scan),
            "planning": timed(scan, planned),
            "encodeWrite": timed(planned, written),
            "wall": timed(started, written),
        },
    }
    write(work / "offer.json", report)
    print(slot, decisions, report["timesMs"], flush=True)
    return report


def run(public, output):
    public, output = Path(public).resolve(strict=True), Path(output).resolve()
    check(
        not output.exists()
        and not output.is_relative_to(public)
        and not output.is_relative_to(Path(__file__).resolve().parents[2]),
        "fresh external output",
    )
    output.mkdir()
    cache = None
    times = {}
    for slot in range(START, START + 73, 24):
        check(shutil.disk_usage(output).free > 19.75 * 2**30, "disk reserve")
        start = perf_counter()
        pending = Cache.open(public) if cache is None else cache.advance(sealed(slot))
        offer(pending, output, start)
        cache = pending
        times[slot] = timed(start, perf_counter())
    write(output / "elapsed.json", times)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public")
    parser.add_argument("output")
    args = parser.parse_args()
    run(args.public, args.output)
