"""Replay the retained input, fee, time, authority and application checks without running an EVM."""

import argparse
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.evidence import receipts
from research.stock_recovery.audit import retained
from research.stock_recovery.meter import CLOCKS
from research.stock_recovery.run import charge
from research.stock_refresh.audit import advance_bytes, check_link
from research.stock_refresh.producer import (
    DAYS,
    ORIGIN,
    ROUTE,
    START,
    SWITCH,
    digest,
    sealed,
)
from research.stock_refresh.replay import (
    BLOCK_SECONDS,
    BUILD_SECONDS,
    MIDNIGHT,
    read_reference,
    unpack,
)
from research.stock_windows.select import FIRST
from tools.r19.compact import hx

from .prepare import CUT, PRELUDE
from .replay import POINTS, inputs, read
from .window import LAGS, clocks

# Independent local rehearsal. This digest covers the common prefix and every alternative.
ORDERED = "e6bde2f36fe6fe1d540d36da3f64c4cfcb1edce0de5ae0eb53b483bd27bc09ab"
DEPLOYMENTS = (
    (
        "23d4d7e620be82007e415ceb89341beccc9b4a0c13aac8904ab4d8cc6397645a",
        "0x3b6ac74cbdeff22eb07b11d37ed08725ecd77b5f69d1f8211ddc5583fe77b890",
    ),
    (
        "577d55affc33bb0ccbe3746a131aafc2e186d9a0207b7073aa29c89bf4add090",
        CLOCKS["y"].runtime,
    ),
    (
        "a2ca8cb490fb2676fc0d478a08357dee2b20c786f695078a12aeb98fab9560ca",
        "0x14fdca8d75f7138c53cdd3626720992a94fbc7d2e00bedf85308234dbce7c822",
    ),
)


def common(work, base, early, jobs, result):
    original = read_reference(base)
    rows = result["transactions"]
    check(
        len(rows) == DAYS + 3
        and result["receipts"] == receipts(rows)
        and result["bootstrap"] == hx(CLOCKS["y"].pin)
        and result["setup"] == charge(rows[:2])
        and result["application"] == charge(rows[2:3])
        and result["prepared"] == charge(rows[3:]),
        "unexpected verification cost or receipts",
    )
    for i, (tx, (code, runtime)) in enumerate(zip(rows[:3], DEPLOYMENTS, strict=True)):
        retained(work, tx)
        check(
            tx["status"] == 1
            and tx["to"] is None
            and tx["sha256"] == code
            and tx["runtimeHash"] == runtime
            and tx["timestamp"] == PRELUDE + (i - 2) * BLOCK_SECONDS,
            "unexpected deployment or date",
        )
    genesis = jobs["origins"][0]["accepted"]
    author = rows[0]["sender"]
    others = rows[-1]["sender"]
    check(
        others != author and jobs["origins"][0]["root"] == genesis,
        "wrong caller or initial state",
    )
    previous = None
    for i, item in enumerate(jobs["preparations"]):
        tx = rows[3 + i]
        s = item["selection"]
        after = jobs["origins"][i + 1]
        check(
            tx["action"] == "prepare"
            and tx["sender"] == (author if i < SWITCH else others)
            and tx["seat"] == int(i >= SWITCH)
            and tx["timestamp"] == PRELUDE + BUILD_SECONDS + (i + 1) * BLOCK_SECONDS
            and tx["acceptedHeight"] == 0
            and tx["acceptedRoot"] == genesis
            and tx["day"] == FIRST + i
            and s["supportSlot"] <= CUT.slot
            and tx["gas"] == original[i]["gas"]
            and tx["sha256"] == original[i]["sha256"]
            and after["day"] == FIRST + i + 1
            and after["epoch"] == s["epoch"]
            and after["root"] == s["root"]
            and after["authorized"] == s["next"]
            and after["accepted"] == genesis,
            "invalid preparation",
        )
        check_link(
            work, tx, item, early / str(CUT.slot), f"prepare-{i}.bin", genesis, previous
        )
        previous = s
    check(
        rows[-1]["timestamp"] == MIDNIGHT - 300
        and jobs["origins"][-1]["day"] == ORIGIN,
        "incorrect handover time",
    )
    return rows, genesis, previous


def branch(work, rows, genesis, previous, offers, lag, report, consumption=None):
    folder, packet = offers[-1]
    _, row = unpack(folder, "advance.bin", packet)
    slot = int(folder.name)
    s = packet["selection"]
    txs = report["transactions"]
    chosen = txs[0]
    out = work / f"{slot}-{lag}"
    at = MIDNIGHT + (slot - START) * 30 + lag
    check(
        len(txs) == len(offers) + 1
        and report["receipts"] == receipts(rows + txs)
        and report["delivery"] == charge([chosen])
        and report["success"] == charge(rows[3:] + [chosen])
        and report["refused"] == charge(txs[1:])
        and chosen["sender"] == rows[0]["sender"]
        and chosen["action"] == "advance"
        and chosen["timestamp"] == report["included"] == at
        and chosen["acceptedHeight"] == row["height"]
        and chosen["acceptedRoot"] == row["root"] == report["root"]
        and report["state"] == row["stateCommitment"]
        and report["epoch"] == s["epoch"]
        and report["support"] == slot
        and report["delay"] == lag
        and report["timing"]
        == clocks(s["epoch"], slot, row["timeMs"])[LAGS.index(lag)],
        "incorrect publication or timing",
    )
    check_link(out, chosen, packet, folder, "advance.bin", genesis, previous)
    if consumption is None:
        check(report["observed"] is None, "unexpected consumer claim")
    else:
        consumption(report["observed"], chosen, row)
    for i, ((path, offer), loss) in enumerate(zip(offers, txs[1:], strict=True), 1):
        check(
            loss["status"] == 0
            and not loss["logs"]
            and loss["sender"] == rows[-1]["sender"]
            and loss["action"] == ("duplicate" if path == folder else "stale")
            and loss["revertSelector"] == hx(keccak(b"BadLink()")[:4])
            and loss["storageBeforeAndAfter"] == txs[-1]["storageBeforeAndAfter"]
            and loss["timestamp"] == at + i * BLOCK_SECONDS
            and loss["acceptedHeight"] == row["height"]
            and retained(out, loss) == advance_bytes(path, offer),
            "wrong refusal",
        )
    check(chosen["sha256"] == txs[-1]["sha256"], "different duplicate bytes")


def audit(work, base, early, warm, references, consumption=None):
    jobs, offers, times = inputs(early, warm, references)
    result = read(work / "result.json")
    check(
        result["times"] == times
        and result["plan"]
        == {
            "route": ROUTE,
            "seal": CUT.tip_sha256,
            "lastOrigin": jobs["origins"][-1],
            "hash": sha256(
                (early / str(CUT.slot) / "all.json").read_bytes()
            ).hexdigest(),
            "cuts": [sealed(k).tip_sha256 for k in (START, *POINTS)],
        },
        "changed schedule or timing",
    )
    rows, genesis, previous = common(work, base, early, jobs, result)
    cases = result["branches"]
    positions = [(i, lag) for i in range(1, len(offers) + 1) for lag in LAGS]
    for (i, lag), report in zip(positions, cases, strict=True):
        branch(work, rows, genesis, previous, offers[:i], lag, report, consumption)
    check(
        digest([result["receipts"], *[c["receipts"] for c in cases]]) == ORDERED,
        "unexpected receipt sequence",
    )
    return {
        "base": len(rows),
        "cases": len(cases),
        "attempts": sum(len(c["transactions"]) for c in cases),
        "digest": ORDERED,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    fields = ("work", "reference", "early", "warm", "references")
    for field in fields:
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    print(audit(*(getattr(args, name) for name in fields)))
