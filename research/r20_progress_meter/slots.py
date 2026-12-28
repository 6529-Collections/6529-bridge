"""Read-only observations of the interpreter state, independent of event logs."""

import json

from eth_hash.auto import keccak

from research.r20_large_meter.evidence import ENVELOPE, hx, read, word
from research.r20_large_meter.meter import ROOT, check, m

from .evidence import arguments
from .source import checked


def layout(case, host):
    artifact = json.loads(
        checked(
            ROOT / case.build,
            "lab/work/foundry-out/R20Medium.sol/R20Medium.json",
            case.artifact,
        )
    )
    check(
        hx(keccak(m.raw(artifact["deployedBytecode"]["object"]))) == host,
        "host bytecode",
    )
    layout = artifact["storageLayout"]
    labels = {x["label"]: x for x in layout["storage"]}
    base = {k: int(x["slot"]) for k, x in labels.items()}
    check(labels["accepted"]["type"] == labels["published"]["type"], "different heads")
    entries = layout["types"][labels["accepted"]["type"]]["members"]
    offset = next(int(x["slot"]) for x in entries if x["label"] == "blockRoot")
    return {
        **{
            k: base[k]
            for k in (
                "observation",
                "lastHeight",
                "progress",
                "supportedSlot",
                "authorized",
            )
        },
        **{k: base[k] + offset for k in ("accepted", "published")},
    }


def keys(case, doc, frames):
    slots = layout(case, doc["runtime"]["R20Medium"])
    row, body = next(
        (r, d)
        for r, d in reversed(frames)
        if r["accepted"] and r["action"] == "R20Medium.advance"
    )
    (packet,) = arguments("advance", body)
    links, weights, _memo, start, _stop = read(ENVELOPE, packet)
    s = links[0][0][1]
    day = 20746 + s[2] // 288
    fix = doc["publications"][1]
    from eth_abi import encode

    digest = keccak(encode([ENVELOPE[0]], [links]))
    scope = keccak(
        word(int(row["to"], 16))
        + m.raw(case.bootstrap)
        + word(32)
        + m.raw(fix["root"])
        + word(6024 + 23)
        + word(day)
        + s[11]
        + keccak(weights)
        + digest
    )
    result = {
        k: word(slots[k])
        for k in ("lastHeight", "supportedSlot", "accepted", "published")
    }
    result["authority"] = keccak(word(day) + word(slots["authorized"]))
    result["tag"] = keccak(word(start) + keccak(scope + word(slots["progress"])))
    for p in doc["publications"]:
        result[str(p["to"])] = keccak(m.raw(p["root"]) + word(slots["observation"]))
    return result


def snapshot(meter, address, slots):
    from ethereum_types.bytes import Bytes20, Bytes32

    host = Bytes20(m.raw(address))
    return {
        k: hx(word(int(meter.pre.get_storage(host, Bytes32(key)))))
        for k, key in slots.items()
    }


def verify(doc, history, race, frames, records):
    prep = race["blocks"]["preparation"]
    publish = race["blocks"]["publish"]
    finish = race["blocks"]["advance"]
    by_id = {r["number"]: r for r, _ in frames}
    check(
        set(records) == {"before", *(str(n) for n in by_id if n >= prep)},
        "storage sequence",
    )
    for key, s in records.items():
        n = prep - 1 if key == "before" else int(key)
        height = 6064 if n >= finish else 6024 if n >= publish else 264
        old = 6064 if n >= finish else 6024
        check(
            s["authority"] == history[-1]["roster"]
            and s["tag"] == (race["tag"] if n >= prep else hx(bytes(32))),
            "progress changed",
        )
        check(
            int(s["lastHeight"], 16) == height
            and int(s["supportedSlot"], 16) == old + 23,
            "support",
        )
        for role, slot in (("accepted", old), ("published", height)):
            check(
                s[role] == next(w["root"] for w in history if w["slot"] == slot), "head"
            )
        for p in doc["publications"]:
            check(
                s[str(p["to"])]
                == (p["commitment"] if p["to"] <= height else hx(bytes(32))),
                "archive",
            )
