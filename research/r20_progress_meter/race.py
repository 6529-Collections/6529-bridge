"""Reconstruct the mid-prepare publication and trace each rejected variant."""

from eth_hash.auto import keccak

from research.r20_large_meter.evidence import ENVELOPE, hx, read
from research.r20_large_meter.meter import check
from research.r20_modules_meter.comparison import ancestry

from .evidence import arguments, publish


def verify(doc, frames, history, fix, final, selected):
    chosen, fields = fix
    prepared = final[-2][0]
    advance, last = final[-1]
    (packet,) = arguments("advance", last)
    params = read(ENVELOPE, packet)
    (step,) = [
        (r, d)
        for r, d in frames
        if r["accepted"] and r["action"] == "R20Medium.publishFix"
    ]
    row, body = step
    actual, path = arguments("publishFix", body)
    anchor = bytes.fromhex(history[0]["root"][2:])
    check(
        actual == fields and fields[2] == 6024 and selected[2] == 6064,
        "published fix state",
    )
    ancestry(path, 264, anchor, fields)
    publish(row, [], chosen, doc["publications"][1])
    check(
        prepared["number"] < row["number"] < advance["number"]
        and [prepared["seat"], row["seat"], advance["seat"]] == [1, 0, 2],
        "caller order",
    )
    roles = {
        "preparation": prepared["number"],
        "publish": row["number"],
        "advance": advance["number"],
    }
    stale = None
    for r, data in frames:
        number = r["number"]
        if number <= prepared["number"] or r["accepted"]:
            continue
        error = r["refused"]
        fn = r["action"].split(".")[-1]
        args = arguments(fn, data)
        if fn == "publishFix":
            state, other = args
            if number < row["number"]:
                if error == "WrongState()":
                    check(state[2] == fields[2] - 1 and other == path, "wrong state")
                    kind = "wrongState"
                else:
                    check(
                        error == "BadWitness()"
                        and state == fields
                        and other == path[:-1],
                        "short proof",
                    )
                    kind = "shortProof"
            else:
                check(error == "BadSequence()" and body == data, "repeat fix")
                kind = "duplicateFix"
        elif fn == "prepare":
            check(
                number > row["number"]
                and error == "AlreadyInstalled()"
                and data == final[-2][1],
                "duplicate preparation",
            )
            kind = "duplicatePreparation"
        elif fn == "catchUp":
            offered, stale = args
            check(
                number > row["number"]
                and offered == packet
                and error == "BadSequence()",
                "old public link",
            )
            ancestry(stale, 264, anchor, selected)
            kind = "staleCatchUp"
        elif fn == "advance":
            if number > advance["number"]:
                check(
                    error == "BadSequence()"
                    and data == last
                    and r["seat"] != advance["seat"],
                    "replayed winner",
                )
                kind = "duplicateAdvance"
            else:
                altered = read(ENVELOPE, args[0])
                diffs = [
                    i
                    for i, (a, b) in enumerate(zip(altered, params, strict=True))
                    if a != b
                ]
                check(len(diffs) == 1 and number > row["number"], "tampered envelope")
                field = diffs[0]
                link = params[0][0]
                expected = (
                    ((*link[:2], link[2][:-1], *link[3:]),),
                    params[1][:-1] + bytes([params[1][-1] ^ 1]),
                    params[2][:-1],
                )
                check(
                    field < len(expected)
                    and altered[field] == expected[field]
                    and error == ("WrongRoster()" if field == 1 else "BadSequence()"),
                    "unexpected refusal",
                )
                kind = ("link", "rows", "memo")[field]
        else:
            raise ValueError("unrecognized probe")
        check(kind not in roles, "repeated probe")
        roles[kind] = number
    check(
        stale
        and {
            "duplicatePreparation",
            "duplicateFix",
            "shortProof",
            "wrongState",
            "staleCatchUp",
            "duplicateAdvance",
            "memo",
            "rows",
            "link",
        }
        <= roles.keys(),
        "missing race controls",
    )
    return {
        "blocks": roles,
        "savedMemoKeccak": hx(keccak(params[2])),
        "envelopeKeccak": hx(keccak(packet)),
        "envelopeBytes": len(packet),
        "history264to6024": len(path),
        "history264to6064": len(stale),
        "history6024to6064": len(params[0][0][2]),
        "scope": history[-1]["scope"],
        "tag": history[-1]["tags"][-1],
    }
