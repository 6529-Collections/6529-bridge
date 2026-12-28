"""Use retained native wallet evidence on the three warm publication branches."""

import argparse
import json
from functools import partial
from hashlib import sha256
from pathlib import Path

from reader.codec import check, parse
from research.stock_warm.audit import audit
from research.stock_warm.replay import replay

from .application import live, meter, verify
from .witness import EPOCHS, WALLET

OBSERVATIONS = "5d0d223fec7d4b384186ea5fd8d48b833b05d762a0373c82f4eb35b473541bb7"


def evidence_digest(branches):
    """Pin the complete ordered readouts, policy decisions and metered branches."""
    rows = [[r["support"], r["delay"], r["observed"]] for r in branches]
    data = json.dumps(rows, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode()).hexdigest()


def pinned(folder, pin):
    data = (folder / "wallet-manifest.json").read_bytes()
    check(sha256(data).hexdigest() == pin, "different application manifest")
    receipt = parse(data)
    check(receipt["wallet"] == "0x" + WALLET.hex(), "unexpected selection")
    for name in [
        "21110.json",
        *[f"{k}-{e}.json" for k in ("day", "binding") for e in EPOCHS],
    ]:
        check(
            receipt["digests"][name]
            == sha256((folder / name).read_bytes()).hexdigest(),
            "input changed",
        )


def check_all(public, artifacts, app, base, early, warm, folder, work, pin, read_only):
    pinned(folder, pin)
    if not read_only:
        replay(
            public,
            artifacts,
            app,
            base,
            early,
            warm,
            folder,
            work,
            consumer=partial(live, folder),
            meter=partial(meter, folder),
        )
    report = audit(work, base, early, warm, folder, consumption=partial(verify, folder))
    raw = (work / "result.json").read_bytes()
    branches = parse(raw)["branches"]
    check(evidence_digest(branches) == OBSERVATIONS, "changed application evidence")
    policies = [r["observed"]["policy"] for r in branches]
    totals = {k: sum(sample[k]["allowed"] for sample in policies) for k in policies[0]}
    check(
        totals
        == {
            "receipt": 12,
            "finality": 6,
            "checked": 0,
            "requiresSameDay": 0,
            "requiresTwo": 0,
        },
        "different age, amount or cycle tests",
    )
    print(report, totals)
    for epoch in EPOCHS:
        chosen = [r["observed"] for r in branches if r["epoch"] == epoch]
        for name in chosen[0]["calls"]:
            values = {
                (r["calls"][name]["gas"], r["calls"][name]["calldata"]) for r in chosen
            }
            check(len(values) == 1, "read changed between inclusion windows")
            print(epoch, name, *values.pop())
    print("observations", OBSERVATIONS)
    print("report", sha256(raw).hexdigest())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    names = ("public", "artifacts", "app", "base", "early", "warm", "folder", "work")
    for name in names:
        p.add_argument(name, type=Path)
    p.add_argument("--manifest-sha256", required=True)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    check_all(
        *(getattr(args, n).resolve() for n in names), args.manifest_sha256, args.verify
    )
