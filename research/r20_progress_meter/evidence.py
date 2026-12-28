"""Decode V32 progress, the authenticated roster trajectory and both race histories."""

import rlp
from eth_abi import encode
from eth_hash.auto import keccak

from identity.verify import member
from research.r20_large_input.source import committee
from research.r20_large_meter.evidence import (
    ABI,
    ENVELOPE,
    FIELDS,
    OBS,
    STATE,
    describe,
    event,
    h,
    hx,
    image,
    point,
    read,
    registry,
    word,
)
from research.r20_large_meter.meter import check, m
from research.r20_modules_meter.comparison import ancestry
from tools.r19.population import roster

from .source import CLOCK, SLOTS

CALLS = {
    **ABI,
    "handover": ["bytes"],
    "catchUp": ["bytes", "bytes"],
    "publishFix": [FIELDS, "bytes"],
}
EMPTY = bytes(32)
FIRST = 20746


def arguments(method, data):
    types = CALLS[method]
    check(
        data[:4] == keccak((method + "(" + ",".join(types) + ")").encode())[:4],
        "selector",
    )
    return read(types, data[4:])


def tables(case, frames, bills):
    pages = []
    addresses = []
    roots = {}
    pairs = order = keys = None
    for (r, data), bill in zip(frames, bills, strict=True):
        fn = r["action"].split(".")[-1]
        if fn == "constructor":
            continue
        args = arguments(fn, data)
        if not r["accepted"]:
            continue
        if fn == "stage":
            check(keys is None, "stage after registration")
            page = args[0]
            pages.append(page)
            code = bytearray([0])
            for i in range(0, len(page), 176):
                code += (
                    h("KeyId.v1", 4, keccak(page[i : i + 48])) + page[i + 48 : i + 176]
                )
            addresses.append(image(bill["contracts"], code, r))
        elif fn == "register":
            check(keys is None, "double registration")
            pairs, order = args
            keys = registry(pages, pairs, order, case.seats)
            code = (
                bytes(1) + case.seats.to_bytes(2, "big") + b"".join(addresses) + order
            )
            image(bill["contracts"], code, r)
        elif fn in ("install", "reuse"):
            day = FIRST + len(roots)
            if fn == "install":
                check(args[:2] == (day, keccak(pairs)), "table identity")
            weights = args[-1]
            check(len(weights) == 9 * case.seats, "weight width")
            native = roster(
                day,
                b"".join(
                    row + weights[9 * j : 9 * j + 9] for j, row in enumerate(keys)
                ),
            )
            roots[day] = native, weights
    check(len(roots) == 22, "active tables")
    return roots


def support(link, step, weights):
    """Open the selected native seed and sum the seven credited duty groups."""
    s = link[0][1]
    epoch = s[4] + 2
    parent = link[1]
    encoded = encode(["bytes32", FIELDS], [keccak(b"6529.State.v2"), parent[1]])
    words = [encoded[i : i + 32] for i in range(0, len(encoded), 32)]
    seed = member(
        hx(link[5][5]), parent[0], words, b"\x0c\x11" + (epoch - 2).to_bytes(8, "big")
    )
    n = len(weights) // 9
    groups = committee(s[0], epoch, seed, n)
    indices = [idx for g in groups[:7] for idx in g]
    credited = sum(int.from_bytes(weights[9 * i : 9 * i + 8], "big") for i in indices)
    votes, w, x, f = step["tally"]
    check(
        len(set(indices)) == 7 * n // 8
        and credited == votes
        and 6 * votes > 2 * max(2 * x, w - f),
        "endorsements",
    )
    return credited


def result(row, logs, output=b""):
    check(
        hx(keccak(rlp.encode(logs))) == row["logsHash"]
        and hx(keccak(output)) == row["returnHash"],
        "unexpected events or return at " + str(row["number"]),
    )


def prepared(row, controller, scope, stop, memo):
    tag = keccak(scope + word(stop) + keccak(memo))
    check(memo and tag != EMPTY, "progress")
    log = event(
        controller,
        "Prepared(bytes32,uint8,bytes32,bytes)",
        [scope, word(stop), tag],
        encode(["bytes"], [memo]),
    )
    result(row, [log])
    return hx(tag)


def publish(row, logs, point, publication):
    _, root, state, _, slot, height, stamp, _, _, authority, _, _ = point
    observation = encode([OBS], [(point, slot + 16, slot + 23, authority)])
    digest = keccak(observation)
    ctl = m.raw(row["to"])
    check(
        (publication["to"], publication["root"], publication["commitment"])
        == (slot, hx(root), hx(digest)),
        "observation",
    )
    logs.extend(
        [
            event(
                ctl, f"Remembered(bytes32,bytes32,{OBS})", [root, digest], observation
            ),
            event(
                ctl,
                "Advanced(bytes32,uint64,bytes32,uint64)",
                [root, word(height)],
                state + word(stamp),
            ),
        ]
    )
    result(row, logs, encode([STATE], [point]))


def split(case, prior, through, segment, stops, day, authority):
    fields = []
    tags = []
    for row, body in segment:
        method = row["action"].split(".")[-1]
        (packet,) = arguments(method, body)
        fields.append(read(ENVELOPE, packet))
    links, weights = fields[0][:2]
    ctl = m.raw(segment[0][0]["to"])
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
                ctl,
                m.raw(case.bootstrap),
                32,
                prior,
                through,
                day,
                authority,
                keccak(weights),
                keccak(encode([ENVELOPE[0]], [links])),
            ],
        )
    )
    lo = 0
    for i, ((row, _), (same, used, memo, start, end), stop) in enumerate(
        zip(segment, fields, stops, strict=True)
    ):
        check(
            same == links
            and used == weights
            and start == lo
            and end == stop
            and bool(memo) == bool(lo),
            "handoff",
        )
        if stop < 8:
            check(
                row["action"] == "R20Medium.prepare"
                and row["preview"] == segment[i + 1][0]["seat"],
                "replacement",
            )
            tags.append(prepared(row, ctl, scope, stop, fields[i + 1][2]))
        lo = stop
    (link,) = links
    return link, weights, hx(scope), tags


def windows(case, doc, frames, bills, initial):
    tables_by_day = tables(case, frames, bills)
    segments = []
    pending = []
    for row, body in frames:
        if not row["accepted"] or row["action"].split(".")[-1] not in (
            "prepare",
            "handover",
            "advance",
        ):
            continue
        pending.append((row, body))
        if row["action"] != "R20Medium.prepare":
            segments.append(pending)
            pending = []
    check(not pending and len(segments) == 22, "unfinished")
    prior = initial[2]
    old = 0
    authorized = initial[-1][11]
    summary = []
    for j, (slot, segment, step) in enumerate(
        zip(SLOTS, segments, doc["frontiers"], strict=True)
    ):
        day = FIRST + j
        row = segment[-1][0]
        ctl = m.raw(row["to"])
        through = old + 23 if old else 0
        link, weights, scope, tags = split(
            case, prior, through, segment, doc["stops"], day, authorized
        )
        root, state = point(link[0])
        s = link[0][1]
        native, used = tables_by_day[day]
        check(
            s[11] == native.root == authorized
            and weights == used
            and tuple(step["tally"][1:]) == native.header[3:],
            "unauthorized roster",
        )
        check(
            s[0] == initial[-1][0]
            and s[-1] == initial[4][s[1] - 1]
            and s[2] == slot == 8 * s[4]
            and s[3] == 1000 * (CLOCK + slot * 300),
            "native checkpoint",
        )
        check(
            step["from"] == old
            and len(link[2]) == step["pathBytes"]
            and step["published"] == (6064 if j == 21 else 264),
            "checkpoint boundary",
        )
        ancestry(link[2], old, prior, s)
        parent = point(link[1])[0]
        suffix = [describe(f) for f in link[-1]]
        check(
            len(suffix) == 8
            and all(
                at == slot + 16 + i and prev == (suffix[i - 1][1] if i else parent)
                for i, (at, _, _, prev) in enumerate(suffix)
            ),
            "continuity",
        )
        target = suffix[0][1]
        last = suffix[-1][1]
        check(
            [step[k] for k in ("root", "target", "support")]
            == [hx(x) for x in (root, target, last)],
            "support endpoints",
        )
        votes = support(link, step, weights)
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
                word(slot + 23) + b"".join(word(x) for x in step["tally"]),
            ),
        ]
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
            32,
        )
        if j < 21:
            check(s[12] != EMPTY, "missing successor")
            logs.append(
                event(
                    ctl,
                    "Authorized(uint32,bytes32,bytes32)",
                    [word(day + 1), s[12], root],
                    b"",
                )
            )
        if j in (0, 21):
            check(row["action"] == "R20Medium.advance", "publication method")
            publish(row, logs, selected, doc["publications"][0 if j == 0 else -1])
        else:
            check(row["action"] == "R20Medium.handover", "frontier method")
            logs.append(
                event(
                    ctl,
                    "Handover(uint32,bytes32,bytes32)",
                    [word(day + 1), root, s[12]],
                    b"",
                )
            )
            result(row, logs)
        if j == 20:
            fix = selected, s
        summary.append(
            {
                "slot": slot,
                "root": hx(root),
                "scope": scope,
                "tags": tags,
                "roster": hx(native.root),
                "votes": votes,
                "numbers": [r["number"] for r, _ in segment],
            }
        )
        old, prior, authorized = slot, root, s[12]
    return summary, fix, segments[-1], s
