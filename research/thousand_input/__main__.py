"""Reconstruct and round-trip the offline staged inputs for the sealed Trial 05 archive."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check

from . import PRIOR, package, payloads, readback
from .source import PACKED, SUFFIX


def fingerprint(data):
    return {
        "bytes": len(data),
        "sha256": sha256(data).hexdigest(),
        "keccak": "0x" + keccak(data).hex(),
    }


def records(data):
    """Keep each submitted ABI argument set intact, including the function selector."""
    for i, (method, slot, payload) in enumerate(payloads(data)):
        values = readback(method, payload)
        meta = {"slot": slot, "method": method}
        if method == "votes":
            meta.update(start=values[1], count=len(values[4]))
        yield f"{i:02d}-{method}-{slot}.bin", meta, payload


def summary(data, calls):
    return {
        "suffixSha256": SUFFIX,
        "archiveSha256": PACKED,
        "manifest": "0x" + data["manifest"].hex(),
        "evidence": fingerprint(data["evidence"]),
        "prior": fingerprint(encode([PRIOR], [data["prior"]])),
        "claim": fingerprint(data["claim"]),
        "roots": {
            str(i): "0x" + data["roots"][i].hex()
            for i in (264, 287, 296, 304, *range(311, 321))
        },
        "masks": {str(k): f"{v:0250x}" for k, v in data["masks"].items()},
        "weights": {str(k): v for k, v in data["weights"].items()},
        "late": {str(k): v for k, v in data["late"].items()},
        "omitted": data["omitted"],
        "voteCounts": data["voteCounts"],
        "totalBytes": sum(len(payload) for _, _, payload in calls),
        "maxBytes": max(len(payload) for _, _, payload in calls),
        "calls": [
            {"file": filename, **meta, **fingerprint(payload)}
            for filename, meta, payload in calls
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("work", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    check(
        not work.exists()
        and not work.is_relative_to(Path(__file__).resolve().parents[2])
        and not work.is_relative_to(args.archive.resolve()),
        "use a fresh output directory outside the inputs",
    )
    data = package(args.archive)
    calls = list(records(data))
    check(len(calls) == 37, "different staged call count")
    result = summary(data, calls)
    report = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("ascii")
    check(sha256(report).hexdigest() == EXPECTED, "different Trial 05 ABI summary")
    work.mkdir(parents=True)
    for name, value in (
        ("evidence.abi", data["evidence"]),
        ("prior.abi", encode([PRIOR], [data["prior"]])),
        ("claim.bin", data["claim"]),
        *((name, value) for name, _, value in calls),
        ("summary.json", report),
    ):
        with (work / name).open("xb") as stream:
            stream.write(value)
    print(result["weights"], result["late"], result["totalBytes"], result["maxBytes"])


EXPECTED = "a0df8873189aa08c755ced3d9b368a145407d41b179b160dfadde47101141de6"

if __name__ == "__main__":
    main()
