"""Verify V34 prepared work independently of the source packet generator."""

from eth_abi import encode
from eth_hash.auto import keccak

from research.r20_early_meter.evidence import credit
from research.r20_large_meter.evidence import (
    ENVELOPE,
    OBS,
    STATE,
    event,
    hx,
    point,
    word,
)
from research.r20_large_meter.meter import check, m
from research.r20_modules_meter.comparison import ancestry
from research.r20_progress_meter.evidence import FIRST, arguments, result, tables
from research.r20_progress_meter.source import CLOCK, SLOTS
from tools.r19.compact import POINT
from tools.r19.native_relay import FRAME

from .meter import CASE, packet


def binding(pre, post, prior, through):
    row, payload = pre
    (full,), rows, empty, base, stop = packet(row, payload)
    (rest,), weights, memo, start, end = packet(*post)
    check(
        (base, stop, start, end) == (0, 4, 4, 7)
        and not empty
        and memo
        and rows == weights,
        "handoff",
    )
    check(
        row["preview"] == post[0]["seat"] and post[0]["preview"] == row["seat"],
        "sender change",
    )
    digest = keccak(encode([ENVELOPE[0]], [(full,)]))
    check(
        rest[:2] == full[:2]
        and rest[2] == digest
        and not any(rest[3:5])
        and not any(full[3:5]),
        "bound inputs",
    )
    check(
        rest[5] == (full[5][8],) and rest[-1] == full[-1][stop:] and len(rest[-1]) == 3,
        "suffix",
    )
    selected = full[0][1]
    day = FIRST + selected[2] // 288
    controller = m.raw(row["to"])
    scope = keccak(
        encode(
            [
                "address",
                "bytes32",
                "uint32",
                "bytes32",
                "uint64",
                "uint32",
                "bytes32",
                "bytes32",
                "bytes32",
            ],
            [
                controller,
                m.raw(CASE.bootstrap),
                34,
                prior,
                through,
                day,
                selected[11],
                keccak(rows),
                digest,
            ],
        )
    )
    # Compute the tag from the short, actually submitted packet, including
    # the entire signed frame and the sole remaining terminal proof.
    hashes = [keccak(encode([FRAME], [f])) for f in rest[-1]]
    tail = keccak(
        encode([POINT, POINT, "bytes", "bytes32[]"], [*rest[:2], rest[5][0], hashes])
    )
    tag = keccak(scope + word(stop) + keccak(memo) + tail)
    result(
        row,
        [
            event(
                controller,
                "Prepared(bytes32,uint8,bytes32,bytes)",
                [scope, word(stop), tag],
                encode(["bytes"], [memo]),
            )
        ],
    )
    return (
        full,
        rows,
        {
            "scope": hx(scope),
            "tag": hx(tag),
            "tail": hx(tail),
            "memo": hx(keccak(memo)),
            "digest": hx(digest),
            "remainingFrames": [hx(x) for x in hashes],
            "endpointOpening": hx(keccak(rest[5][0])),
            "prepare": row["number"],
            "finish": post[0]["number"],
            "fullBytes": len(payload),
            "remainingBytes": len(post[1]),
        },
    )


def publish(doc, row, selected, logs):
    _, root, state, _, slot, height, stamp, _, _, roster, _, _ = selected
    observed = encode([OBS], [(selected, slot + 16, slot + 22, roster)])
    digest = keccak(observed)
    (entry,) = [p for p in doc["publications"] if p["to"] == slot]
    check(
        (entry["root"], entry["commitment"]) == (hx(root), hx(digest)), "published root"
    )
    ctl = m.raw(row["to"])
    logs.extend(
        [
            event(ctl, f"Remembered(bytes32,bytes32,{OBS})", [root, digest], observed),
            event(
                ctl,
                "Advanced(bytes32,uint64,bytes32,uint64)",
                [root, word(height)],
                state + word(stamp),
            ),
        ]
    )
    result(row, logs, encode([STATE], [selected]))


def history(doc, frames, bills, initial):
    by_day = tables(CASE, frames, bills)
    good = [
        (r, d)
        for r, d in frames
        if r["accepted"]
        and r["action"].split(".")[-1] in ("prepare", "advance", "handover")
    ]
    prior = initial[2]
    authorized = initial[-1][11]
    old = 0
    checks = []
    for j, (slot, step, pre, post) in enumerate(
        zip(SLOTS, doc["frontiers"], good[::2], good[1::2], strict=True)
    ):
        full, weights, record = binding(pre, post, prior, old + 22 if old else 0)
        row = post[0]
        check(
            pre[0]["action"] == "R20Medium.prepare"
            and row["action"]
            == ("R20Medium.advance" if j in (0, 21) else "R20Medium.handover"),
            "sequence",
        )
        controller = m.raw(row["to"])
        s = full[0][1]
        root, state = point(full[0])
        day = FIRST + j
        native, used = by_day[day]
        check(
            native.root == s[11] == authorized
            and used == weights
            and native.header[3:] == tuple(step["tally"][1:]),
            "roster",
        )
        check(
            s[0] == initial[-1][0]
            and s[-1] == initial[4][s[1] - 1]
            and s[2] == slot == 8 * s[4]
            and s[3] == 1000 * (CLOCK + slot * 300),
            "slot",
        )
        check(
            step["from"] == old and step["published"] == (6064 if j == 21 else 264),
            "public boundary",
        )
        ancestry(full[2], old, prior, s)
        target, last, credits = credit(full, weights, step)
        check(
            [hx(x) for x in (root, target, last)]
            == [step[k] for k in ("root", "target", "support")],
            "native endpoints",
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
            s[11],
            target,
            34,
        )
        logs = [
            event(
                controller,
                "Realized(uint64,bytes32,bytes32,bytes32)",
                [word(s[4]), root],
                point(full[1])[0] + target,
            ),
            event(
                controller,
                "Supported(uint64,bytes32,bytes32,uint64,uint64,uint64,uint64,uint64)",
                [word(s[4] + 2), target, last],
                word(slot + 22) + b"".join(word(x) for x in step["tally"]),
            ),
        ]
        if j < 21:
            check(s[12] != bytes(32), "next authority")
            logs.append(
                event(
                    controller,
                    "Authorized(uint32,bytes32,bytes32)",
                    [word(day + 1), s[12], root],
                    b"",
                )
            )
        if j in (0, 21):
            publish(doc, row, selected, logs)
        else:
            logs.append(
                event(
                    controller,
                    "Handover(uint32,bytes32,bytes32)",
                    [word(day + 1), root, s[12]],
                    b"",
                )
            )
            result(row, logs)
        if j == 20:
            fixrow, data = next((r, d) for r, d in frames if r["number"] == 121)
            fields, proof = arguments("publishFix", data)
            check(fields == s and len(proof) == 583, "fix state")
            ancestry(proof, 264, m.raw(checks[0]["root"]), fields)
            publish(doc, fixrow, selected, [])
        record.update(
            slot=slot,
            root=hx(root),
            target=hx(target),
            last=hx(last),
            roster=hx(authorized),
            credits=credits,
            tally=step["tally"],
        )
        checks.append(record)
        prior, authorized, old = root, s[12], slot
    return checks


def storage(report, doc, checks):
    expected = checks[-1]
    state = report["state"]
    check(
        set(state) == {"before", *(str(n) for n in range(118, 139))},
        "snapshot coverage",
    )
    for key, record in state.items():
        n = 117 if key == "before" else int(key)
        latest = 6064 if n >= 137 else 6024 if n >= 121 else 264
        accepted = 6064 if n >= 137 else 6024
        check(
            record["authority"] == expected["roster"]
            and record["tag"] == (expected["tag"] if n >= 118 else hx(bytes(32))),
            "saved progress",
        )
        check(
            int(record["lastHeight"], 16) == latest
            and int(record["supportedSlot"], 16) == accepted + 22,
            "support",
        )
        for field, slot in (("published", latest), ("accepted", accepted)):
            check(
                record[field] == next(x["root"] for x in checks if x["slot"] == slot),
                "head",
            )
        for p in doc["publications"]:
            check(
                record[str(p["to"])]
                == (p["commitment"] if p["to"] <= latest else hx(bytes(32))),
                "archive",
            )
