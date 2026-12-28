"""Match the complete conditional interpreter replay to both Prague transports."""

import json
import sys
from collections import Counter

import rlp

from research.r20_catchup_meter.review import MODULES, STOP, prague_total
from research.r20_large_meter.compare import group
from research.r20_large_meter.evidence import h, image, registry, unpack
from research.r20_large_meter.meter import validate
from tools.r19.population import roster

from .buffered import FALLBACK, encode, write
from .comparison import delta
from .meter import (
    CODE,
    OUT,
    PIN,
    ROOT,
    USERS,
    check,
    inputs,
    m,
    priority,
    transport,
)


def witness(r, w, b):
    check(r["number"] == w["number"] and b["logs"] == len(w["logs"]), "witness")
    logs = [
        [m.raw(addr), [m.raw(x) for x in topics], m.raw(data)]
        for addr, topics, data in w["logs"]
    ]
    check(m.hx(m.keccak(rlp.encode(logs))) == r["logsHash"], "RLP logs")
    if r["contract"]:
        check(
            w["output"] is None
            and b["contracts"][r["contract"]]["codeHash"] == r["returnHash"],
            "deployment code",
        )
    else:
        reply = m.raw(w["output"])
        check(m.hx(m.keccak(reply)) == r["returnHash"], "return")
        if r["refused"]:
            check(reply == m.keccak(r["refused"].encode())[:4] and not logs, "refused")
    check(
        b["stateGas"] == b["calculatedAmsterdamStateGas"] == 1530 * b["stateBytes"]
        and b["gasUsed"] == max(b["preRefund"] - b["refund"], b["calldataFloor"]),
        "gas arithmetic",
    )


def membership(doc, frames, bills):
    pages = []
    addresses = []
    roots = {}
    day = 20746
    for (r, data), b in zip(frames, bills, strict=True):
        fn = r["action"].split(".")[-1]
        if not r["accepted"] or fn not in ("stage", "register", "install", "reuse"):
            continue
        args = unpack(r, data)
        if fn == "stage":
            (page,) = args
            pages.append(page)
            code = bytearray([0])
            for start in range(0, len(page), 176):
                code += (
                    h("KeyId.v1", 4, m.keccak(page[start : start + 48]))
                    + page[start + 48 : start + 176]
                )
            addresses.append(image(b["contracts"], code, r))
        if fn == "register":
            pairs, order = args
            ids = registry(pages, pairs, order, 256)
            image(b["contracts"], bytes([0, 1, 0]) + b"".join(addresses) + order, r)
        if fn in ("install", "reuse"):
            if fn == "install":
                check(args[:2] == (day, m.keccak(pairs)), "identity order")
            weights = args[-1]
            check(len(weights) == 9 * 256, "weight count")
            native = roster(
                day,
                b"".join(row + weights[j * 9 : j * 9 + 9] for j, row in enumerate(ids)),
            )
            step = doc["frontiers"][day - 20746]
            check(
                day == 20746 + step["slot"] // 288
                and list(native.header[3:]) == step["tally"][1:],
                "denominator",
            )
            roots[day] = m.hx(native.root)
            day += 1
    check(len(roots) == 22, "daily roots")
    return roots


def older_prefix(frames, bills):
    # Only the 13 successful module deployments have measured Amsterdam costs in V30.
    prior = ROOT / "meter30-first/jump"
    failure = json.loads(m.read(prior / "failed.json", STOP))
    chunks = [(prior / f"{i}.json").read_bytes() for i in range(1, 14)]
    check(
        m.digest(b"".join(chunks)) == MODULES and failure["source"] == transport.PIN,
        "frozen V30 boundary",
    )
    result = {}
    for (r, _), b, chunk in zip(frames[:13], bills[:13], chunks, strict=True):
        old = json.loads(chunk)["bill"]
        check(old["name"] == b["name"] == r["action"], "module order")
        result[b["name"]] = {
            "v30": old["gasUsed"],
            "v31": b["gasUsed"],
            "delta": b["gasUsed"] - old["gasUsed"],
        }
    return result


def audit(folder, pin, output):
    priority()
    check(all((p / folder).resolve().parent == p for p in (OUT, FALLBACK)), "folder")
    (base,) = [p for p in (OUT, FALLBACK) if (p / folder / "result.json").is_file()]
    target = base / folder
    check(
        target.resolve().parent == base and (base / output).resolve().parent == base,
        "scratch",
    )
    doc, frames, gaps = inputs()
    compared = delta(doc, frames, gaps)
    record = json.loads(m.read(target / "result.json", pin))
    check(
        record["source"] == PIN
        and record["build"] == CODE
        and record["program"] == m.REV
        and record["empty"] == gaps
        and record["chain"] == 31337
        and record["blockLimit"] == transport.BLOCK,
        "conditions",
    )
    bills = record["calls"]
    prefix = m.digest(
        b"".join((target / f"{r['number']}.json").read_bytes() for r, _ in frames[:54])
    )
    check(
        prefix == "ddb0af3986ff9f7f2e3c1ce19d07f233d111f0744c946aa985add5bd741a01d9",
        "interrupted receipts",
    )
    successes = []
    refused = []
    for (r, data), bill, raw in zip(frames, bills, record["witnesses"], strict=True):
        validate(r, bill)
        witness(r, raw, bill)
        check(
            json.loads((target / f"{r['number']}.json").read_bytes())
            == dict(raw, bill=bill),
            "numbered witness",
        )
        (successes if r["accepted"] else refused).append((r, bill))
    (alt,) = record["standby"]
    terminal = successes[-1][1]
    check(
        terminal["name"] == "R20Medium.catchUp"
        and alt["origin"] == USERS[1]
        and terminal["origin"] == USERS[2]
        and alt["timestamp"] == terminal["timestamp"] + 300,
        "replacement",
    )
    check(
        all(
            alt[k] == terminal[k]
            for k in (
                "name",
                "to",
                "inputKeccak",
                "gasLimit",
                "logsKeccak",
                "returnHash",
                "gasUsed",
                "preRefund",
                "slotWrites",
                "contracts",
                "refused",
            )
        ),
        "standby output",
    )
    check(
        frames[-2][1] == frames[-1][1] and frames[-1][0]["refused"] == "BadSequence()",
        "duplicate",
    )
    roots = membership(doc, frames, bills)
    check(
        all(
            row["roster"] == roots[20746 + row["slot"] // 288]
            for row in compared["windows"]
        ),
        "opened tables",
    )
    parts = {
        "initial": successes[:24],
        "handovers": successes[24:-2],
        "final": successes[-2:],
        "success": successes,
        "refusals": refused,
    }
    check(
        all(
            prague_total([r for r, b in rows]) == doc["costs"][name]
            for name, rows in parts.items()
        ),
        "source accounting",
    )
    for j, transition in enumerate(doc["transitions"]):
        i = 24 + j * 3
        check(
            transition["link"] == prague_total([r for r, b in successes[i : i + 2]])
            and transition["other"] == prague_total([successes[i + 2][0]]),
            "phase costs",
        )
    summaries = {k: group(rows) for k, rows in parts.items()}
    methods = {
        method: group(
            [(r, b) for r, b in successes if r["action"].endswith("." + method)]
        )
        for method in sorted({r["action"].split(".")[-1] for r, b in successes})
    }
    errors = {
        err: group([(r, b) for r, b in refused if r["refused"] == err])
        for err in sorted({r["refused"] for r, b in refused})
    }
    check(
        Counter(r["refused"] for r, b in refused)
        == {
            "AlreadyInstalled()": 2,
            "MissingPage()": 2,
            "WrongRoster()": 1,
            "MissingAuthority()": 1,
            "InvalidWeights()": 2,
            "BadSequence()": 3,
            "WrongAncestor()": 1,
            "BadWitness()": 1,
        },
        "probe labels",
    )
    summary = {
        "source": PIN,
        "build": CODE,
        "result": pin,
        "prefix54": prefix,
        "program": m.REV,
        "costs": summaries,
        "methods": methods,
        "refused": errors,
        "afterSetup": group(successes[24:]),
        "terminalPreparation": group(successes[-2:-1]),
        "terminalPublication": group(successes[-1:]),
        "previousConstructors": older_prefix(frames, bills),
        "pragueComparison": compared,
        "roots": roots,
    }
    print("audit", base / output, write(base, base / output, encode(summary)))
    print(summaries)


if __name__ == "__main__":
    audit(*sys.argv[1:])
