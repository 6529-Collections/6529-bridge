"""Offline weighted multi-committee genesis, grouped votes and old finality."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab
from tools.r19.shs_prefix import LAYOUT

from . import build, install, package


def run(archive, work, size):
    archive, work = archive.resolve(), work.resolve()
    check(not work.is_relative_to(archive), "choose work outside the native archive")
    payload = encode(LAYOUT, package(archive, size))
    artifacts = build(work, size)
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        result = install(lab, archive, size)
        runtimes = {k: hx(keccak(raw(rpc("eth_getCode", address, "latest"))))
                    for k, address in lab.addresses.items()}
    summary = {k: hx(v) if type(v) is bytes else v for k, v in result.items()}
    summary.update(prefixSha256=sha256(payload).hexdigest(), runtimeKeccak=runtimes,
                   count=len(lab.receipts), gas=sum(r["gas"] for r in lab.receipts),
                   maximum=max(r["gas"] for r in lab.receipts), inputBytes=sum(r["size"] for r in lab.receipts))
    for name, output in (("receipts", lab.receipts), ("summary", summary)):
        (work / (name + ".json")).write_bytes((json.dumps(output, sort_keys=True, indent=2) + "\n").encode())
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("size", type=int, choices=(2000, 4096))
    args = parser.parse_args()
    result = run(args.archive, args.work, args.size)
    print("accepted old prefix", result["head"], result["count"], "receipts,", result["gas"], "gas")
