"""Independent, offline Amsterdam pricing. This program has no RPC or signing endpoint."""

import argparse
import json
import os
import shutil
from pathlib import Path

# This import also verifies both runner digests and the exact EELS revision.
from research.r20_small64 import meter27 as model

ROOT = Path(os.environ.get("R20_V28_OUTPUT", model.BASE / "r20-wide")).resolve()


def replay(source, pin, target, setup):
    if os.name == "nt":
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        if not kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000):
            print("using inherited priority", flush=True)
    model.require(source.is_relative_to(ROOT) and target.parent == ROOT, "lab paths")
    report = json.loads(
        model.read(source / ("setup.json" if setup else "run.json"), pin)
    )
    if setup:
        receipts = report
        model.require(
            receipts[-1]["action"] == "R20Medium.install" and len(receipts) in (20, 22),
            "expected 256-seat setup",
        )
    else:
        model.require(report["version"] == 28, "wrong version")
        receipts = report["receipts"]
    target.mkdir()
    runner = model.Meter(model.ams)
    for actor in sorted({r["sender"] for r in receipts}):
        runner.actor(model.raw(actor))
    for r in receipts:
        n = r["number"]
        model.require(
            r["dataFile"] == f"{n}.bin"
            and 1 <= n - runner.counter <= 2
            and r["size"] <= 125000,
            "unexpected sequence",
        )
        if n == runner.counter + 2:
            model.require(r["action"] == "R20Medium.advance", "unexpected time advance")
            runner.counter += 1
        model.require(shutil.disk_usage(ROOT).free > 19.75 * 2**30, "storage reserve")
        data = model.read(source / r["dataFile"], r["sha256"])
        model.require(
            model.hx(model.keccak(data)) == r["calldata"] and len(data) == r["size"],
            "changed payload",
        )
        dest = model.raw(r["to"]) if r["to"] else None
        limit = model.LIMIT
        if setup and len(receipts) == 20 and r is receipts[-1]:
            # A clean diagnostic uses the unchanged prestate to measure the cost
            # beyond the failed cap. Never applied to a signed replay.
            try:
                runner.run(
                    r["action"],
                    model.raw(r["sender"]),
                    data,
                    to=dest,
                    gas_limit=limit,
                    timestamp=r["timestamp"],
                    preview=True,
                )
            except ValueError as exc:
                model.require(
                    str(exc).startswith("R20Medium.install failed "),
                    "unexpected diagnostic",
                )
                print(str(exc), flush=True)
                (target / "failed-16m.json").write_text(
                    json.dumps(
                        {"reason": str(exc), "limit": limit, "tx": r["calldata"]}
                    )
                )
                limit = 24_000_000
        b = runner.run(
            r["action"],
            model.raw(r["sender"]),
            data,
            to=dest,
            gas_limit=limit,
            timestamp=r["timestamp"],
            revert=r["refused"],
        ).bill
        model.require(
            b["gasLimit"] == limit
            and max(b["gasUsed"], b["preRefund"]) <= limit
            and b["nonce"] == r["nonce"]
            and b["to"] == (r["to"] or r["contract"])
            and not b["mockValueWei"],
            "wrong context",
        )
        model.require(
            b["returnHash"] == r["returnHash"]
            and b["logsKeccak"] == r["logsHash"]
            and b["inputKeccak"] == r["calldata"],
            "different output",
        )
        if r["refused"]:
            model.require(not b["slotWrites"] and not b["contracts"], "failed writes")
        if not setup and r["contract"]:
            model.require(
                b["returnHash"] == report["runtime"][r["action"].split(".")[0]],
                "different runtime",
            )
        (target / f"{n}.json").write_bytes(json.dumps(b, sort_keys=True).encode())
    data = (
        json.dumps(
            {"program": model.REV, "source": pin, "calls": runner.bills}, sort_keys=True
        )
        + "\n"
    ).encode()
    (target / "result.json").write_bytes(data)
    print("complete", len(runner.bills), model.digest(data), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("pin")
    cli.add_argument("target", type=Path)
    cli.add_argument("--setup", action="store_true")
    args = cli.parse_args()
    replay(args.source.resolve(), args.pin, args.target.resolve(), args.setup)
