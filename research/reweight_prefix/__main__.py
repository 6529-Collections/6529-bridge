"""Compile and replay a stable-membership update on a new, local Prague chain."""

import argparse
import json
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import Lab

from research.short_prefix import COMPANIONS

from . import build, install


def run(archive, companion, work, seats):
    archive, companion, work = archive.resolve(), companion.resolve(), work.resolve()
    check(not work.is_relative_to(archive) and not work.is_relative_to(companion.parent),
          "choose an external work directory")
    artifacts = build(work, seats)
    with chain() as rpc:
        lab = Lab(rpc, artifacts)
        result = install(lab, archive, companion, seats)
        runtimes = {k: hx(keccak(raw(rpc("eth_getCode", address, "latest"))))
                    for k, address in lab.addresses.items()}
    summary = {k: hx(v) if type(v) is bytes else v for k, v in result.items()}
    summary.update(seats=seats, companionSha256=COMPANIONS[seats], runtimeKeccak=runtimes,
                   count=len(lab.receipts), gas=sum(r["gas"] for r in lab.receipts),
                   maximum=max(r["gas"] for r in lab.receipts), inputBytes=sum(r["size"] for r in lab.receipts),
                   largest=max(r["size"] for r in lab.receipts))
    count = (seats + 127) // 128
    updates = lab.receipts[-count:]
    check(all(r["action"] == "BlsWindow.openRoster" for r in updates), "wrong update span")
    summary.update(updateCalls=count, updateGas=sum(r["gas"] for r in updates),
                   updateBytes=sum(r["size"] for r in updates))
    for name, output in (("receipts", lab.receipts), ("summary", summary)):
        (work / (name + ".json")).write_bytes((json.dumps(output, sort_keys=True, indent=2) + "\n").encode())
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("companion", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("seats", type=int, choices=tuple(COMPANIONS))
    args = parser.parse_args()
    result = run(args.archive, args.companion, args.work, args.seats)
    print("verified incoming weights", result["head"], result["count"], "receipts,", result["gas"], "gas")
