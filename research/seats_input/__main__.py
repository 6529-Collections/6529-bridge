"""Emit only the pinned Trial 04 application inputs to a fresh offline directory."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check

from . import FRAME, LINK, PRIOR, package
from .frame import mask
from .source import SUFFIX


def fingerprint(data):
    return {
        "bytes": len(data),
        "sha256": sha256(data).hexdigest(),
        "keccak": "0x" + keccak(data).hex(),
    }


def calls(data):
    link = data["link"]
    for index, frame in enumerate(link[-1]):
        if not index:
            method = f"begin({LINK})"
            encoded = encode([LINK], [(*link[:-1], [frame])])
        else:
            method = f"resume(bytes32,{FRAME}[])"
            encoded = encode(
                ["bytes32", FRAME + "[]"], [data["roots"][311 + index], [frame]]
            )
        payload = keccak(method.encode())[:4] + encoded
        yield {
            "slot": 312 + index,
            "votes": len(frame[5]),
            "voters": f"{mask(frame[5]):016x}",
            **fingerprint(payload),
        }


def summary(data):
    return {
        "suffixSha256": SUFFIX,
        "manifest": "0x" + data["manifest"].hex(),
        "evidence": fingerprint(data["evidence"]),
        "prior": fingerprint(encode([PRIOR], [data["prior"]])),
        "claim": fingerprint(data["claim"]),
        "roots": {
            str(i): "0x" + data["roots"][i].hex()
            for i in (264, 287, 296, 304, 311, 312, 320)
        },
        "masks": {str(k): f"{v:016x}" for k, v in data["masks"].items()},
        "weights": {str(k): v for k, v in data["weights"].items()},
        "late": {str(k): v for k, v in data["late"].items()},
        "singleFrameCalls": list(calls(data)),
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
    result = summary(data)
    expected = json.loads(Path(__file__).with_name("expected.json").read_bytes())
    check(result == expected, "different Trial 04 ABI output")
    work.mkdir(parents=True)
    for name, value in (
        ("evidence.abi", data["evidence"]),
        ("prior.abi", encode([PRIOR], [data["prior"]])),
        ("claim.bin", data["claim"]),
    ):
        with (work / name).open("xb") as stream:
            stream.write(value)
    with (work / "summary.json").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(result["evidence"], result["masks"], result["weights"])


if __name__ == "__main__":
    main()
