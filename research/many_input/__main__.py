"""Prepare the private 32-signature schedule for one closed population."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import encode

from reader.codec import check
from research.thousand_input import __main__ as control

from . import PRIOR, package, payloads, readback
from .source import pins


def report(result):
    return (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("ascii")


def compare_control(data):
    """The original 42-signature schedule must reproduce the exact previous summary."""
    calls = list(control.records(data))
    actual = sha256(report(control.summary(data, calls))).hexdigest()
    check(actual == control.EXPECTED, "Trial 05 control differs")
    return actual


def assemble(data):
    size = data["seats"]
    expected = pins(size)
    calls = []
    blobs = {
        "prior.abi": encode([PRIOR], [data["prior"]]),
        "claim.bin": data["claim"],
        "evidence.abi": data["evidence"],
    }
    for i, (method, slot, raw) in enumerate(payloads(data)):
        args = readback(method, raw)
        name = f"{i:03d}-{method}-{slot}.bin"
        call = {
            "file": name,
            "slot": slot,
            "method": method,
            **control.fingerprint(raw),
        }
        if method == "votes":
            call.update(start=args[1], count=len(args[4]))
        calls.append(call)
        blobs[name] = raw
    pages = sum((n + 31) // 32 for n in data["voteCounts"])
    check(len(calls) == 10 + pages, "different call count")
    result = {
        "trial": expected["trial"],
        "seats": size,
        "lastSlot": expected["last"],
        "suffixSha256": expected["suffix"],
        "archiveSha256": expected["raw"],
        "manifest": "0x" + data["manifest"].hex(),
        "evidence": control.fingerprint(data["evidence"]),
        "prior": control.fingerprint(blobs["prior.abi"]),
        "claim": control.fingerprint(data["claim"]),
        "roots": {
            str(i): "0x" + data["roots"][i].hex()
            for i in (264, 287, 296, 304, *range(311, 321))
        },
        "masks": {str(i): f"{m:0{size // 4}x}" for i, m in data["masks"].items()},
        "weights": data["weights"],
        "late": data["late"],
        "omitted": data["omitted"],
        "voteCounts": data["voteCounts"],
        "signaturesPerPage": 32,
        "totalBytes": sum(c["bytes"] for c in calls),
        "maxBytes": max(c["bytes"] for c in calls),
        "calls": calls,
    }
    if size == 1000:
        result["control42Sha256"] = compare_control(data)
    return result, blobs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--size", type=int, required=True, choices=(1000, 2000, 4096))
    args = parser.parse_args()
    work = args.work.resolve()
    check(
        not work.exists()
        and not work.is_relative_to(Path(__file__).resolve().parents[2])
        and not work.is_relative_to(args.archive.resolve()),
        "use a fresh directory outside the inputs",
    )
    result, blobs = assemble(package(args.archive, args.size))
    blobs["summary.json"] = report(result)
    digest = sha256(blobs["summary.json"]).hexdigest()
    check(digest == pins(args.size)["report"], "different canonical report")
    work.mkdir(parents=True)
    for name, raw in blobs.items():
        with (work / name).open("xb") as stream:
            stream.write(raw)
    print(
        args.size,
        len(result["calls"]),
        result["totalBytes"],
        result["maxBytes"],
        digest,
    )


if __name__ == "__main__":
    main()
