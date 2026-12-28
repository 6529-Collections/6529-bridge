"""Reconstruct the remaining ABI calls from the signed archive after a partial frame."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns

from eth_abi import decode

from reader.codec import check
from research.thousand_input.wire import call, readback

from .profiles import Trial


def recover(trial, data, size, head, status):
    """Only an unfinished nonempty frame can begin this handoff demonstration."""
    check(len(status) == 96, "wrong progress length")
    slot, verified, complete = decode(["uint64", "uint32", "bool"], status)
    check(
        312 <= slot <= 320
        and data["roots"][slot] == head
        and not complete
        and 0 < verified < data["voteCounts"][slot - 312],
        "not the expected partial frame",
    )
    started = False
    compact = getattr(trial, "sliced", False)
    check(not compact or verified % size == 0, "partial compact page")
    for method, height, wire in trial.calls(data, size):
        if not started and height == slot and method == "votes":
            if compact:
                ref = data["frames"][slot - 312]
                frame, start, voters, hashes, signatures = trial.expand(
                    trial.wire.readback(method, wire), ref
                )
            else:
                frame, start, voters, hashes, signatures = readback(method, wire)
            started = head == frame and start <= verified < start + len(signatures)
            if started and start < verified:
                # The replacement may use a different page size. It takes only
                # the unverified suffix of its first overlapping page.
                wire = call(
                    method,
                    [head, verified, voters, hashes, signatures[verified - start :]],
                )
        if started:
            yield method, height, wire
    check(started, "no exact page continuation")


def encode_tail(rows):
    return b"".join(len(wire).to_bytes(4, "big") + wire for _, _, wire in rows)


def journal(rows):
    """Compare the exact remaining actions independent of transaction boundaries."""
    for method, height, wire in rows:
        if method != "votes":
            yield method, height, wire
            continue
        head, start, voters, hashes, signatures = readback(method, wire)
        for pos, signature in enumerate(signatures, start):
            yield method, height, head, pos, voters, hashes, signature


def same_tail(original, replacement):
    for before, after in zip(journal(original), journal(replacement), strict=True):
        check(before == after, "different continuation")


def cold_relay(archive, trial, size, head, status, expected):
    """A separate unsigned process only receives the public coordinates and source directory."""
    args = [
        sys.executable,
        "-B",
        "-m",
        "research.thousand_delivery.resume",
        str(archive.resolve(strict=True)),
        str(trial.seats),
        str(size),
        head.hex(),
        status.hex(),
    ]
    if trial.sliced:
        args.append("--sliced")
    start = perf_counter_ns()
    result = subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        check=True,
        timeout=240,
    )
    elapsed = perf_counter_ns() - start
    check(result.stdout == encode_tail(expected), "different reconstructed calls")
    check(len(expected) > 0, "empty continuation")
    offset = 0
    remaining = []
    for method, slot, _ in expected:
        width = int.from_bytes(result.stdout[offset : offset + 4], "big")
        offset += 4
        remaining.append((method, slot, result.stdout[offset : offset + width]))
        offset += width
    check(offset == len(result.stdout), "unconsumed continuation")
    return remaining, {
        "head": "0x" + head.hex(),
        "offset": decode(["uint64", "uint32", "bool"], status)[1],
        "calls": len(expected),
        "rebuildMs": round(elapsed / 1e6, 3),
        "tailSha256": hashlib.sha256(result.stdout).hexdigest(),
        "nextSha256": hashlib.sha256(expected[0][2]).hexdigest(),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("seats", type=int)
    p.add_argument("size", type=int)
    p.add_argument("head", type=bytes.fromhex)
    p.add_argument("status", type=bytes.fromhex)
    p.add_argument("--sliced", action="store_true")
    args = p.parse_args()
    trial = Trial(args.seats, args.sliced)
    payloads = recover(
        trial, trial.package(args.archive), args.size, args.head, args.status
    )
    sys.stdout.buffer.write(encode_tail(payloads))


if __name__ == "__main__":
    main()
