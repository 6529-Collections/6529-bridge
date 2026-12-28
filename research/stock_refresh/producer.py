"""Isolated source reader for four successive sealed cuts of the signed year."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import perf_counter, process_time

from reader.codec import check
from research.stock_index import Pin
from research.stock_recovery.builder import Builder, encode_link
from research.stock_recovery.run import prior
from research.stock_windows import Reader, plan, terminal
from research.stock_windows.select import DAY, FIRST, assess
from tools.r19.compact import hx

DAYS = 365
START = DAYS * DAY
ORIGIN = FIRST + DAYS
SWITCH = 183
SLICES = {
    START - 80: (0, SWITCH),
    START: (SWITCH, 233),
    START + 24: (233, 283),
    START + 48: (283, 333),
    START + 72: (333, DAYS),
}
SLOTS = {
    1051120: "fcd43aba51c434b710c84d61be9cd4035bdf95e556a123efb7f6a1e41376b7ec",
    1051200: "4db19ef8904ab5f75856a05407a89398c7d806fa2e6ae11fc3e3380ecaaf25f7",
    1051224: "3f1bd3d2f6d4e06f65bb991df72fa9d34b50369e48ab373c558936fd79f802f8",
    1051248: "6e857b89ea25f48408a52a086a62a9b56b3373ca2b49d0415b7b13503b3fbc12",
    1051272: "8648e5cdabca534383afd00988279367d38a2f2f251e8fc6bbabd861b0d93859",
}
ROUTE = "9efecde5c9fc251061693c0b267497cf74ddcea969365abf6ae8e4c05a174bc1"
EXPECTED = {
    131400: "621f8b9333e84f36c9f294da88c9d905cfe66ed6eba8271e9592abd4a9bc0a36",
    131403: "f92dee9bc37b85406f203f1d93b7baed0789d223ef9e6e4bebfb6cf6862b4dde",
    131406: "7f438b8307d213adc9f56890b72e19878b3d9034fd71071b064054d6d256cf31",
}


def digest(value):
    return sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def sealed(slot):
    check(slot in SLOTS, "unrecognized archive cut")
    return Pin(slot, SLOTS[slot])


def choose(source, route):
    """Choose the most recent locally supported E. Never substitute current finality or T."""
    high = source.index.tip["finalizedEpoch"]
    checks = []
    for e in range(high, START // 8 - 1, -1):
        record = source.records.get(e)
        if record is None:
            checks.append([e, "no record"])
            continue
        candidate = assess(source, record, ORIGIN)
        checks.append([e, candidate["result"]])
        if candidate["result"] == "eligible":
            check(candidate["supportSlot"] <= source.index.pin.slot, "future support")
            return terminal(source, route, epoch=e), checks
    return None, checks


def marker(route, index, start):
    root, height, epoch = prior(route, index, start)
    auth = route["handover"][index - 1]["next"] if index else hx(start[-1][11])
    return {
        "day": FIRST + index,
        "root": hx(root),
        "height": height,
        "epoch": epoch,
        "authorized": auth,
        "accepted": hx(start[2]),
    }


def encode_file(work, name, builder, item, origin):
    t = perf_counter()
    encoded = encode_link(builder.link(item, origin, accepted=0))
    elapsed = perf_counter() - t
    with (work / name).open("xb") as output:
        output.write(encoded)
    return {
        "sha256": sha256(encoded).hexdigest(),
        "length": len(encoded),
        "buildMs": round(1000 * elapsed, 3),
        "selection": item,
    }


def source_worker(public, work, slot, frontier):
    # Every process observes only the public destination marker and its pinned source prefix.
    wall, cpu = perf_counter(), process_time()
    pin = sealed(slot)
    check(
        not work.exists()
        and not work.is_relative_to(public)
        and not work.is_relative_to(Path(__file__).resolve().parents[2]),
        "fresh private output required",
    )
    work.mkdir(parents=True)
    earlier = [sealed(k) for k in SLOTS if k < slot]
    source = Reader.open(public, pin, earlier=earlier)
    builder = Builder(source)
    scan = perf_counter()
    route = plan(source, DAYS)
    check(
        not route["stop"] and len(route["handover"]) == DAYS and digest(route) == ROUTE,
        "handover sequence changed",
    )
    i = frontier["day"] - FIRST
    check(
        type(i) is int
        and 0 <= i <= DAYS
        and frontier == marker(route, i, builder.start),
        "frontier disagrees with closed history",
    )
    target, decisions = choose(source, route)
    begin, end = SLICES[slot]
    check(
        begin == i <= end
        and source.index.height == slot
        and max(source.records) == source.index.tip["finalizedEpoch"],
        "wrong work interval",
    )
    planned = perf_counter()
    items = []
    for j in range(i, end):
        item = route["handover"][j]
        check(
            item["supportSlot"] <= slot and item["day"] == FIRST + j, "unknown support"
        )
        items.append(
            encode_file(
                work, f"prepare-{j}.bin", builder, item, prior(route, j, builder.start)
            )
        )
    proposal = None
    if target is not None:
        # Queue this input. Its authority might still be in preparation on Ethereum.
        proposal = encode_file(
            work, "advance.bin", builder, target, prior(route, DAYS, builder.start)
        )
        check(
            proposal["sha256"] == EXPECTED[target["epoch"]], "different terminal input"
        )
    check((proposal is None) == (slot <= START), "unexpected eligible window")
    report = {
        "tip": slot,
        "pin": pin.tip_sha256,
        "route": digest(route),
        "begin": frontier,
        "end": marker(route, end, builder.start),
        "finalized": source.index.tip["finalizedEpoch"],
        "choices": decisions,
        "preparations": items,
        "proposal": proposal,
        "timesMs": {
            "scan": round((scan - wall) * 1000, 3),
            "planning": round((planned - scan) * 1000, 3),
            "wall": round((perf_counter() - wall) * 1000, 3),
            "cpu": round((process_time() - cpu) * 1000, 3),
        },
    }
    with (work / "offer.json").open("x", encoding="utf8", newline="\n") as out:
        json.dump(report, out, indent=2)
        out.write("\n")
    print(slot, "ready", len(items), decisions, report["timesMs"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("slot", type=int, choices=SLOTS)
    parser.add_argument("frontier", type=Path)
    args = parser.parse_args()
    source_worker(
        args.public.resolve(),
        args.out.resolve(),
        args.slot,
        json.loads(args.frontier.read_bytes()),
    )
