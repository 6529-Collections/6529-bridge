"""Read-only accounting of the closed Prague trace and the stopped Amsterdam execution."""

import json
import sys
from collections import Counter

import rlp
from eth_abi import encode
from eth_hash.auto import keccak

from research.r20_large_meter.compare import group
from research.r20_large_meter.evidence import (
    ENVELOPE,
    SCHEMA,
    event,
    hx,
    point,
    read,
    word,
)
from research.r20_native.replay import OBS, STATE, describe

from .meter import (
    BUILD,
    CODE,
    LIMIT,
    OUT,
    PIN,
    check,
    dump,
    inputs,
    m,
    priority,
    validate,
)

MODULES = "89f36f7d813bb056c505221b0e6df32e2b8ae8f408ad5952dea91e70a8e87118"
STOP = "7e903fe5770b5a3d3be5bbfd6be407368da65e66945cbbff1ece251b0e63e51d"
HOST = "7c9b05cc30a7e0155876ab05184e9bfeed5c315d6337e0fa622d7ec35d91244e"
SOURCE = "54c22af3a925ba4ff246c847f2d9bb44c11391fef288b6cf5b6fcb435d84221d"


def state_floor(start, pin):
    # Check the layout, source and constructor values used to derive the
    # lower bound. No storage was actually committed by this failed creation.
    lab = BUILD.parent / "lab"
    source = m.read(lab / "test/r19/compact/R20Medium.sol", SOURCE).decode()
    check(
        "published = accepted;" in source
        and "authorized[_day(0)] = accepted.rosterRoot;" in source,
        "host",
    )
    host = json.loads(
        m.read(lab / "work/foundry-out/R20Medium.sol/R20Medium.json", HOST)
    )
    profile = json.loads(m.read(BUILD, CODE))["sizes"]["R20Medium"]
    runtime = m.raw(host["deployedBytecode"]["object"])
    check(
        len(runtime) == profile["sizes"][1] == 9634
        and keccak(runtime).hex() == profile["runtime"],
        "code",
    )
    layout = host["storageLayout"]
    storage = {f["label"]: f for f in layout["storage"]}
    check(
        [
            int(storage[k]["slot"])
            for k in (
                "bootstrap",
                "network",
                "schedule",
                "authorized",
                "accepted",
                "published",
            )
        ]
        == [2, 3, 4, 24, 27, 36],
        "layout",
    )
    check(storage["accepted"]["type"] == storage["published"]["type"], "heads")
    fields = layout["types"][storage["accepted"]["type"]]["members"]
    s = start[-1]
    values = (
        s[0],
        start[2],
        point((bytes(32), s))[1],
        s[4],
        s[4] * 8,
        s[2],
        s[3],
        s[1],
        s[-1],
        s[11],
        bytes(32),
        30,
    )
    nonzero = {
        int(f["slot"])
        for f, v in zip(fields, values, strict=True)
        if v not in (0, bytes(32))
    }
    check(
        nonzero == {0, 1, 2, 3, 4, 5, 6, 8}
        and len(start[4]) == 20
        and all(x != bytes(32) for x in (pin, s[0], s[11], *start[4])),
        "genesis values",
    )
    slots = 3 + len(start[4]) + 2 * len(nonzero)
    cost = (120 + len(runtime) + 64 * slots) * 1530
    return {
        "runtime": len(runtime),
        "nonzeroSlotsIfDeployed": slots,
        "minimumStateGas": cost,
        "excessBeforeExecution": cost - LIMIT,
        "necessaryRuntimeCeilings": [
            {"reserve": reserve, "bytes": (LIMIT - reserve) // 1530 - 120 - 64 * slots}
            for reserve in (0, 500000, 800000)
        ],
    }


def prague_total(rows):
    return {
        "gas": sum(r["gas"] for r in rows),
        "count": len(rows),
        "bytes": sum(r["size"] for r in rows),
    }


def publication(doc, frames, boot, initial):
    # Rebuild the 22 prepared memo handoffs and the Prague output/log hashes.
    prior = public = initial[2]
    through = 0
    n = 0
    current = initial[-1][11]
    for r, body in frames:
        fn = r["action"].split(".")[-1]
        if not r["accepted"] or fn not in ("prepare", "handover", "catchUp"):
            continue
        final = fn == "catchUp"
        packet, *path = read(["bytes", "bytes"] if final else ["bytes"], body[4:])
        links, rows, memo, lo, hi = read(ENVELOPE, packet)
        if fn == "prepare":
            check((lo, hi, memo) == (0, 4, b""), "first half")
            previous, link, weights = r, links, rows
            continue
        check(
            (lo, hi) == (4, 8)
            and rows == weights
            and links == link
            and previous["seat"] == r["preview"],
            "second half",
        )
        step = doc["frontiers"][n]
        slot = step["slot"]
        check(
            slot == (6064 if final else 264 + 288 * n)
            and step["mode"] == fn
            and step["published"] == (6064 if final else 0),
            "public boundary",
        )
        day = 20746 + slot // 288
        (proof,) = link
        s = proof[0][1]
        ctl = m.raw(r["to"])
        digest = keccak(encode([ENVELOPE[0]], [link]))
        scope = keccak(
            encode(
                [
                    "address",
                    "bytes32",
                    "uint32",
                    "bytes32",
                    "bytes32",
                    "uint64",
                    "uint32",
                    "bytes32",
                    "bytes32",
                    "bytes32",
                ],
                [
                    ctl,
                    boot,
                    30,
                    prior,
                    public,
                    through,
                    day,
                    current,
                    keccak(rows),
                    digest,
                ],
            )
        )
        tag = keccak(scope + word(4) + keccak(memo))
        prepare = event(
            ctl,
            "Prepared(bytes32,uint8,bytes32,bytes)",
            [scope, word(4), tag],
            encode(["bytes"], [memo]),
        )
        check(
            previous["logsHash"] == hx(keccak(rlp.encode([prepare])))
            and previous["returnHash"] == hx(keccak(b"")),
            "resume event",
        )
        root, state = point(proof[0])
        parent = point(proof[1])[0]
        target = describe(proof[-1][0])[1]
        last = describe(proof[-1][-1])[1]
        check(
            s[11] == current
            and (step["root"], step["target"], step["support"])
            == (hx(root), hx(target), hx(last))
            and len(proof[2]) == step["pathBytes"],
            "native roots",
        )
        through = slot + 23
        logs = [
            event(
                ctl,
                "Realized(uint64,bytes32,bytes32,bytes32)",
                [word(s[4]), root],
                parent + target,
            ),
            event(
                ctl,
                "Supported(uint64,bytes32,bytes32,uint64,uint64,uint64,uint64,uint64)",
                [word(s[4] + 2), target, last],
                word(through) + b"".join(word(x) for x in step["tally"]),
            ),
        ]
        reply = b""
        if final:
            check(
                n == 21
                and len(path[0]) == step["extraBytes"]
                and hx(keccak(path[0])) == step["proof"],
                "extra path",
            )
            selected = (
                s[0],
                root,
                state,
                s[4],
                slot,
                s[2],
                s[3],
                s[1],
                s[16],
                current,
                target,
                30,
            )
            reply = encode([STATE], [selected])
            obs = encode([OBS], [(selected, slot + 16, through, current)])
            commitment = keccak(obs)
            logs.extend(
                [
                    event(
                        ctl,
                        f"Remembered(bytes32,bytes32,{OBS})",
                        [root, commitment],
                        obs,
                    ),
                    event(
                        ctl,
                        "Advanced(bytes32,uint64,bytes32,uint64)",
                        [root, word(slot)],
                        state + word(s[3]),
                    ),
                ]
            )
            check(
                doc["publications"]
                == [
                    {
                        "from": 0,
                        "to": 6064,
                        "root": hx(root),
                        "commitment": hx(commitment),
                    }
                ],
                "publication",
            )
        else:
            current = s[12]
            check(current != bytes(32), "next roster")
            logs.extend(
                [
                    event(
                        ctl,
                        "Authorized(uint32,bytes32,bytes32)",
                        [word(day + 1), current, root],
                        b"",
                    ),
                    event(
                        ctl,
                        "Handover(uint32,bytes32,bytes32)",
                        [word(day + 1), root, current],
                        b"",
                    ),
                ]
            )
        check(
            r["returnHash"] == hx(keccak(reply))
            and r["logsHash"] == hx(keccak(rlp.encode(logs))),
            "Prague result",
        )
        prior = root
        n += 1
    check(n == 22, "incomplete")


def review(folder, name):
    priority()
    trial = OUT / folder
    check(
        trial.resolve().parent == OUT and (OUT / name).resolve().parent == OUT,
        "lab output",
    )
    doc, frames, gaps = inputs()
    failure = json.loads(m.read(trial / "failed.json", STOP))
    check(
        failure
        == {
            "call": frames[13][0]["calldata"],
            "limit": LIMIT,
            "number": 14,
            "reason": "R20Medium.constructor failed OutOfGasError() 0x",
            "source": PIN,
        },
        "different failure",
    )
    files = [(trial / f"{i}.json").read_bytes() for i in range(1, 14)]
    check(m.digest(b"".join(files)) == MODULES, "module bills")
    billed = []
    for (r, data), raw in zip(frames[:13], files, strict=True):
        receipt = json.loads(raw)
        b = receipt["bill"]
        validate(r, b)
        check(
            b["runtimeBytes"] == b["contracts"][b["to"]]["length"]
            and b["newAccounts"] == 1
            and not b["newSlots"]
            and b["stateGas"] == 1530 * (b["runtimeBytes"] + 120),
            "module state",
        )
        billed.append((r, b))
    boot, initial, *_ = read(SCHEMA, frames[13][1][-2016:])
    check(boot == keccak(encode([SCHEMA[1]], [initial])), "constructor")
    publication(doc, frames, boot, initial)
    rows = doc["receipts"]
    good = [r for r in rows if r["accepted"]]
    bad = [r for r in rows if not r["accepted"]]
    sections = {
        "initial": good[:24],
        "handovers": good[24:-2],
        "final": good[-2:],
        "success": good,
        "refusals": bad,
    }
    check(
        all(prague_total(v) == doc["costs"][k] for k, v in sections.items()),
        "receipt cost",
    )
    result = {
        "source": PIN,
        "build": CODE,
        "program": m.REV,
        "clockGaps": gaps,
        "failure": failure,
        "failurePin": STOP,
        "moduleBills": MODULES,
        "successfulConstructors": group(billed),
        "host": state_floor(initial, boot),
        "prague": doc["costs"],
        "praguePublication": doc["publications"],
        "refused": dict(Counter(r["refused"] for r in bad)),
        "pragueSuccessByMethod": {
            method: prague_total(
                [r for r in good if r["action"].endswith("." + method)]
            )
            for method in sorted({r["action"].split(".")[-1] for r in good})
        },
    }
    print(
        "diagnostic",
        dump(OUT / name, result),
        result["successfulConstructors"],
        result["pragueSuccessByMethod"],
    )


if __name__ == "__main__":
    review(*sys.argv[1:])
