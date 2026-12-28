"""Isolated, local-only cost comparison for ordered Rule 1 unit draws."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from unittest.mock import patch

from eth_hash.auto import keccak

from tools.r19 import scale_roster as u
from .build import build

VARIANTS = ("original", "cache", "paired", "stored", "unrolled", "sized")


def save(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def week(fixed, full, first, draws):
    """One anchor epoch at slot zero for a dense week, plus full cold epochs."""
    total = 7 * draws
    installation = fixed * 7
    preparation = full * total - (full - first if draws == 360 else 0)
    return dict(installs=installation, draws=preparation, total=installation+preparation)


def reads(lab, profile, slot, mix):
    lab.push("DrawReads", "constructor")
    members = u.duty(profile, slot, mix)
    address = lab.addresses[u.NAME]
    result = {}
    for name, count in (("indexHash", 0), ("oneSlice", 1), ("allSlices", len(members))):
        answer = lab.call("DrawReads", "measure", address, slot, mix, count)
        expected = keccak(u.indices(profile, slot, mix)) if not count else bytes(32)
        for i in range(0, count, 200):
            ids = b"".join(u.raw(profile.entries[k]["keyId"]) for k in members[i:i+200])
            expected = keccak(expected + keccak(ids))
        u.check(len(answer) == 64 and answer[32:] == expected, "consumer read differed")
        result[name] = int.from_bytes(answer[:32], "big")
    return result


def cost(lab, profile, mixes, proposers):
    u.deploy(lab, profile)
    for i, proposer in proposers.items():
        u.check(lab.call(u.NAME,"key",i) == proposer, "proposer lookup")
    deployment, *pages = lab.receipts
    fixed = sum(r["gas"] for r in lab.receipts)
    draws = {}
    for epoch, mix in mixes.items():
        tx = u.prepare(lab, profile, epoch, mix)
        draws[epoch] = tx["gas"]
    receipts = lab.receipts.copy()
    full = max(gas for epoch,gas in draws.items() if epoch)
    lab.push(u.NAME, "prepare", 8, mixes[8], seat=2)
    repeat = lab.receipts[-1]["gas"]
    lookup = reads(lab, profile, 71, mixes[8])
    return dict(creation=deployment["gas"], pages=len(pages), maxPage=max(t["gas"] for t in pages),
                append=fixed-deployment["gas"], fixed=fixed, epoch=draws, full=full, repeat=repeat,
                reads=lookup, week={k:week(fixed, full, draws[0], k) for k in (1,2,12,24,360)}), receipts


def compare(directory, variants, root):
    profile = u.load(directory)
    mixes, proposers = u.validate(profile, directory)
    u.check(set(mixes) == set(range(10)), "expected epochs 0..9")
    sha = sha256()
    for height in range(1,73):
        row = u.read(directory/f"{height}.json")
        raw = bytes.fromhex(row["raw"].removeprefix("0x"))
        sha.update(len(raw).to_bytes(8, "big") + raw)
    result = dict(size=profile.size, root=u.hx(profile.root), network=u.hx(profile.network),
                  historySha256=sha.hexdigest(), variants={})
    for name, path in variants.items():
        with u.chain() as rpc:
            report, receipts = cost(u.Lab(rpc, path), profile, mixes, proposers)
        save(root/f"receipts-{profile.size}-{name}.json", receipts)
        result["variants"][name] = report
        print(profile.size, name, report["fixed"], report["full"], report["reads"], flush=True)
    save(root/f"result-{profile.size}.json", result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", nargs="+", type=Path, help="closed native rows 1..72 plus roster and profile")
    parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=VARIANTS)
    parser.add_argument("--out", required=True, type=Path, help="new private scratch directory")
    args = parser.parse_args()
    root = args.out.resolve()
    u.check(not root.exists() and all(not root.is_relative_to(p.resolve()) for p in args.rows), "fresh output only")
    with patch.dict(os.environ, {"RAYON_NUM_THREADS":"2", "TOKIO_WORKER_THREADS":"2"}):
        variants = {v:build(root, v) for v in args.variants}
        for directory in args.rows:
            compare(directory, variants, root)


if __name__ == "__main__":
    main()
