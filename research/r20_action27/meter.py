"""Conditional offline Amsterdam execution of an independently pinned Prague trace."""

import json
import shutil
import sys

from research.r20_small64.meter27 import (
    LIMIT,
    REV,
    Meter,
    ams,
    digest,
    hx,
    keccak,
    raw,
    read,
    require,
)

from .build import WORK


def replay(name, pin, output):
    source, target = WORK / name, WORK / output
    require(
        source.resolve().parent == target.resolve().parent == WORK
        and not target.exists(),
        "private scratch",
    )
    report = json.loads(read(source / "run.json", pin))
    require(
        report["version"] == 27 and report["mode"] in ("checked", "direct"),
        "wrong delivery",
    )
    target.mkdir()
    m = Meter(ams, chain=31337, block_limit=30_000_000)
    for sender in sorted({row["sender"] for row in report["receipts"]}):
        m.actor(raw(sender))
    gaps = []
    for row in report["receipts"]:
        require(shutil.disk_usage(WORK).free > 19.75 * 2**30, "disk reserve")
        n = row["number"]
        require(
            row["dataFile"] == f"{n}.bin"
            and 1 <= n - m.counter <= 3
            and row["size"] <= 125000,
            "sequence",
        )
        gaps.extend(range(m.counter + 1, n))
        require(gaps == report["emptyBlocks"][: len(gaps)], "wrong clock")
        m.counter = n - 1
        data = read(source / row["dataFile"], row["sha256"])
        require(
            len(data) == row["size"] and hx(keccak(data)) == row["calldata"], "input"
        )
        to = raw(row["to"]) if row["to"] else None
        result = m.run(
            row["action"],
            raw(row["sender"]),
            data,
            to=to,
            gas_limit=LIMIT,
            timestamp=row["timestamp"],
            revert=row["refused"],
        )
        b = result.bill
        require(
            b["gasLimit"] == LIMIT
            and b["preRefund"] <= LIMIT
            and b["gasUsed"] <= LIMIT
            and b["nonce"] == row["nonce"]
            and b["to"] == (row["to"] or row["contract"])
            and b["inputKeccak"] == row["calldata"]
            and not b["mockValueWei"],
            "tx context",
        )
        require(
            b["returnHash"] == row["returnHash"] and b["logsKeccak"] == row["logsHash"],
            "output",
        )
        if row["contract"]:
            require(
                b["returnHash"] == report["runtime"][row["action"].split(".")[0]],
                "deployment",
            )
        if row["refused"]:
            require(not b["slotWrites"] and not b["contracts"], "rollback")
        (target / f"{n}.json").write_text(json.dumps(b, sort_keys=True), newline="\n")
    require(gaps == report["emptyBlocks"], "gaps")
    out = (
        json.dumps(
            {
                "program": REV,
                "source": pin,
                "blockLimit": m.block_limit,
                "calls": m.bills,
            },
            sort_keys=True,
        )
        + "\n"
    ).encode()
    (target / "result.json").write_bytes(out)
    print("complete", len(m.bills), digest(out))


if __name__ == "__main__":
    replay(*sys.argv[1:])
