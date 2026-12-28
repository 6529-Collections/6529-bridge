"""Pinned V29 laboratory transcripts in the offline Amsterdam interpreter."""

import ctypes
import json
import os
import shutil
import sys
from pathlib import Path
from time import perf_counter

from research.r20_small64 import meter27 as m

ROOT = Path(os.environ.get("R20_REVIEW_ROOT", m.BASE / "review")).resolve()
OUT = ROOT / "meter29-first"
CASES = {
    "genesis": (
        "gen1024/genesis",
        "febdaa00200510cc29cf1ec37163e19ac917ba79067ec2d41e252a82a08430e4",
        53,
        48,
        83497064,
    ),
    "split": (
        "s256/reuse-16",
        "53acf16f8770c4e6223d048b181039779c9031be3d810d597501ab423d2e0329",
        119,
        91,
        316755770,
    ),
}
USERS = [
    "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266",
    "0x70997970c51812dc3a010c7d01b50e0d17dc79c8",
    "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc",
]
NAMES = [
    "R20Body",
    "R20Proofs",
    "PairPermit",
    "SigGate",
    "TxGate",
    "R20Evidence",
    "Tables",
    "Sign",
    "Window",
    "Checks",
    "Registry",
    "Resume",
    "Route",
    "R20Medium",
]
LIMIT = 16_000_000
BLOCK = 30_000_000
check = m.require


def priority():
    if os.name == "nt":
        k = ctypes.windll.kernel32
        check(k.SetPriorityClass(ctypes.c_void_p(-1), 0x4000), "priority")


def dump(path, data):
    encoded = (json.dumps(data, sort_keys=True) + "\n").encode()
    check(OUT.resolve() == OUT and path.resolve().is_relative_to(OUT), "output")
    check(
        sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) + len(encoded)
        < 100 * 2**20
        and shutil.disk_usage(OUT).free > 100 * 2**20,
        "space",
    )
    with path.open("xb") as f:
        f.write(encoded)
    return m.digest(encoded)


def source(case):
    directory, pin, length, count, total = CASES[case]
    folder = ROOT / "large29-first" / directory
    check(folder.resolve() == folder, "input location")
    report = json.loads(m.read(folder / "run.json", pin))
    rows = report["receipts"]
    ok = [r for r in rows if r["accepted"]]
    genesis = case == "genesis"
    check(
        report["version"] == 29
        and report["profile"] == ("genesis" if genesis else "reuse-16")
        and report["stops"] == [4, 8],
        "case",
    )
    check(
        len(rows) == length and len(ok) == count and sum(r["gas"] for r in ok) == total,
        "known receipt count and cost",
    )
    check(set(report["runtime"]) == set(NAMES), "contracts")
    n = 0
    clock = 1792454400
    jumps = 0
    nonces = [0] * 3
    frames = []
    for i, r in enumerate(rows):
        creation = i < len(NAMES)
        check(
            r["action"]
            == (
                NAMES[i] + ".constructor"
                if creation
                else "R20Medium." + r["action"].split(".")[-1]
            ),
            "order",
        )
        seat = r["seat"]
        check(
            seat in range(3)
            and r["sender"] == USERS[seat]
            and r["nonce"] == nonces[seat],
            "actor",
        )
        nonces[seat] += 1
        check(
            r["accepted"] == (r["refused"] is None)
            and creation == (r["contract"] is not None)
            and (seat == 0) == creation,
            "receipt",
        )
        if creation:
            check(
                r["accepted"]
                and r["returnHash"] == report["runtime"][NAMES[i]]
                and r["to"] is None,
                "runtime",
            )
        else:
            check(r["to"] == rows[13]["contract"], "controller")
        check(
            r["preview"] == (3 - seat if r["accepted"] and not creation else None),
            "standby",
        )
        if r["action"] == "R20Medium.prepare" and r["accepted"]:
            jumps += 1
            n += 1
            slot = report["history"][jumps - 1]["slot"]
            check(
                0 <= r["timestamp"] - (1792454400 + 300 * (slot + 23) + 60) <= 2,
                "native support clock",
            )
        n += 1
        check(
            r["timestamp"] >= clock
            and r["number"] == n
            and r["dataFile"] == f"{n}.bin",
            "sequence",
        )
        clock = r["timestamp"]
        data = m.read(folder / f"{n}.bin", r["sha256"])
        check(
            m.hx(m.keccak(data)) == r["calldata"]
            and len(data) == r["size"] <= 125000
            and len(data) - data.count(0) == r["nonzero"]
            and 0 < r["gas"] <= LIMIT,
            "payload or gas cap",
        )
        frames.append((r, data))
    check(jumps == (0 if genesis else 23), "clock gaps")
    return pin, report, frames


def replay(case, name):
    priority()
    start = perf_counter()
    pin, _, frames = source(case)
    target = OUT / name
    check(target.resolve().parent == OUT and not target.exists(), "fresh scratch")
    target.mkdir(parents=True)
    meter = m.Meter(m.ams, chain=31337, block_limit=BLOCK)
    for user in USERS:
        meter.actor(m.raw(user))
    # A dry, discarded execution from the prestate exercises the replacement
    # caller at a later timestamp without changing the pinned receipt history.
    standby = []
    probe_ids = {
        r["number"]
        for r, _ in frames
        if r["accepted"] and r["action"] == "R20Medium.register"
    }
    probe_ids.add(
        max(
            r["number"]
            for r, _ in frames
            if r["accepted"]
            and r["action"] in ("R20Medium.install", "R20Medium.advance")
        )
    )
    if case == "split":
        probe_ids.add(
            max(
                r["number"]
                for r, _ in frames
                if r["accepted"] and r["action"] == "R20Medium.prepare"
            )
        )
    print(case, len(frames), "input checked", flush=True)
    for r, data in frames:
        n = r["number"]
        check(1 <= n - meter.counter <= 2, "counter")
        meter.counter = n - 1
        options = {
            "to": m.raw(r["to"]) if r["to"] else None,
            "gas_limit": LIMIT,
            "timestamp": r["timestamp"],
            "revert": r["refused"],
        }
        begin = perf_counter()
        try:
            if n in probe_ids:
                actor = m.raw(USERS[r["preview"]])
                preview = meter.run(
                    r["action"],
                    actor,
                    data,
                    preview=True,
                    **dict(options, timestamp=r["timestamp"] + 300),
                ).bill
                standby.append({"number": n, "bill": preview})
            result = meter.run(r["action"], m.raw(r["sender"]), data, **options)
            b = result.bill
            validate(r, b)
            if n in probe_ids:
                check(
                    all(
                        b[key] == preview[key]
                        for key in (
                            "inputKeccak",
                            "returnHash",
                            "logsKeccak",
                            "preRefund",
                            "gasUsed",
                            "slotWrites",
                            "contracts",
                        )
                    ),
                    "replacement result",
                )
            dump(target / f"{n}.json", b)
        except Exception as exc:
            dump(
                target / "failure.json",
                {
                    "source": pin,
                    "reason": str(exc),
                    "limit": LIMIT,
                    "number": n,
                    "calldata": r["calldata"],
                    "completed": len(meter.bills),
                },
            )
            raise
        print(n, round(perf_counter() - begin, 2), "sec", flush=True)
    data = {
        "program": m.REV,
        "source": pin,
        "chain": 31337,
        "blockLimit": BLOCK,
        "calls": meter.bills,
        "standby": standby,
    }
    print(
        case,
        "complete",
        len(meter.bills),
        dump(target / "result.json", data),
        round(perf_counter() - start, 2),
        "sec",
        flush=True,
    )


def validate(r, b):
    check(
        b["gasLimit"] == LIMIT
        and max(b["gasUsed"], b["preRefund"]) <= LIMIT
        and not b["mockValueWei"],
        "limits",
    )
    for x, y in (
        ("action", "name"),
        ("sender", "origin"),
        ("calldata", "inputKeccak"),
        ("nonce", "nonce"),
        ("timestamp", "timestamp"),
        ("size", "inputBytes"),
        ("logsHash", "logsKeccak"),
        ("returnHash", "returnHash"),
        ("refused", "refused"),
    ):
        check(r[x] == b[y], "mismatch " + x)
    check(
        b["to"] == (r["to"] or r["contract"])
        and b["zeroBytes"] == r["size"] - r["nonzero"],
        "origin or encoding",
    )
    if r["refused"]:
        check(
            not b["slotWrites"] and not b["contracts"] and not b["logs"],
            "refused writes",
        )


if __name__ == "__main__":
    replay(*sys.argv[1:])
