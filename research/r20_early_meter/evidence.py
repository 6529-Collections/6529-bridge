"""Independent seven-frame arithmetic and delivery checks for the sealed 256f case."""

from types import SimpleNamespace

from eth_abi import encode
from eth_hash.auto import keccak

from identity.verify import member
from research.r20_early_input.votes import Finality
from research.r20_large_input.source import committee
from research.r20_large_meter.evidence import (
    ENVELOPE,
    FIELDS,
    OBS,
    STATE,
    describe,
    event,
    hx,
    point,
    read,
    word,
)
from research.r20_large_meter.meter import check, m
from research.r20_modules_meter.comparison import ancestry
from research.r20_progress_meter.evidence import FIRST, arguments, result, tables
from research.r20_progress_meter.source import CLOCK, SLOTS
from research.r20_reuse.outbound import state_of
from research.r20_wide_input.source import grouped


def opened(frame, proof):
    header = state_of(frame)
    return Finality.read(
        member(hx(proof), header.fields, header.words, bytes.fromhex("0c1a"))
    )


def credit(link, weight, step):
    """Use the parent seed, actual vote targets and exact two supplied finality openings."""
    s = link[0][1]
    epoch = s[4] + 2
    parent = link[1]
    encoded = encode(["bytes32", FIELDS], [keccak(b"6529.State.v2"), parent[1]])
    words = [encoded[i : i + 32] for i in range(0, len(encoded), 32)]
    seed = member(
        hx(link[5][5]), parent[0], words, b"\x0c\x11" + (epoch - 2).to_bytes(8, "big")
    )
    groups = committee(s[0], epoch, seed, 256)
    suffix = link[-1]
    first = opened(suffix[0], link[5][7])
    last = opened(suffix[-1], link[5][8])
    check(
        first.current_weight == 0
        and first.finalized == (s[4], point(link[0])[0])
        and first.finalized == last.finalized
        and first.current == last.current,
        "native realization",
    )
    target = describe(suffix[0])[1]
    prev = point(parent)[0]
    seen = set()
    totals = [0]
    for offset, frame in enumerate(suffix):
        at, root, _, predecessor = describe(frame)
        check(
            at == s[2] + 16 + offset and prev == predecessor and frame[1][11] == s[11],
            "selected branch",
        )
        vote = grouped(frame[0], at, 256)
        check(vote[8:40] == prev and vote[120:152] == s[11], "duty head")
        if offset:
            check(
                (int.from_bytes(vote[40:48], "big"), vote[48:80]) == first.current
                and (int.from_bytes(vote[80:88], "big"), vote[88:120])
                == (epoch, target),
                "vote endpoints",
            )
            credits = groups[offset - 1]
            check(
                len(credits) == 32 and seen.isdisjoint(credits), "first participation"
            )
            seen.update(credits)
            totals.append(
                totals[-1]
                + sum(int.from_bytes(weight[9 * j : 9 * j + 8], "big") for j in credits)
            )
        prev = root
    earned, w, x, f = step["tally"]
    check(
        all(weight[j] == 2 for j in range(8, len(weight), 9))
        and len(seen) == 192
        and w == x
        and f == 0,
        "active voter profile",
    )
    check(
        totals[-1] == last.current_weight == earned
        and 6 * totals[-2] <= 2 * max(2 * x, w - f) < 6 * earned,
        "first sufficient weight",
    )
    return target, prev, totals


def verify(doc, frames, bills, initial):
    roster = tables(SimpleNamespace(seats=256), frames, bills)
    prior = initial[2]
    old = 0
    authority = initial[-1][11]
    good = [
        (r, d)
        for r, d in frames
        if r["accepted"] and r["action"] in ("R20Medium.handover", "R20Medium.catchUp")
    ]
    history = []
    for j, (slot, (r, data), step) in enumerate(
        zip(SLOTS, good, doc["frontiers"], strict=True)
    ):
        day = FIRST + j
        terminal = slot == 6064
        method = "catchUp" if terminal else "handover"
        check(r["action"] == "R20Medium." + method and step["mode"] == method, "method")
        payload, *extra = arguments(method, data)
        (link,), weights, _, _, _ = read(ENVELOPE, payload)
        root, state = point(link[0])
        s = link[0][1]
        native, table = roster[day]
        check(
            step["from"] == old
            and step["published"] == (slot if terminal else 0)
            and s[0] == initial[-1][0]
            and s[-1] == initial[4][s[1] - 1]
            and s[2] == slot == 8 * s[4]
            and s[3] == 1000 * (CLOCK + slot * 300),
            "clock and roots",
        )
        check(
            weights == table
            and authority == native.root == s[11]
            and tuple(step["tally"][1:]) == native.header[3:],
            "authority",
        )
        ancestry(link[2], old, prior, s)
        target, last, totals = credit(link, weights, step)
        check(
            (step["root"], step["target"], step["support"])
            == (hx(root), hx(target), hx(last)),
            "endpoint",
        )
        ctl = m.raw(r["to"])
        through = slot + 22
        logs = [
            event(
                ctl,
                "Realized(uint64,bytes32,bytes32,bytes32)",
                [word(s[4]), root],
                point(link[1])[0] + target,
            ),
            event(
                ctl,
                "Supported(uint64,bytes32,bytes32,uint64,uint64,uint64,uint64,uint64)",
                [word(s[4] + 2), target, last],
                word(through) + b"".join(word(v) for v in step["tally"]),
            ),
        ]
        reply = b""
        if terminal:
            (path,) = extra
            ancestry(path, 0, initial[2], s)
            check(
                len(path) == 583
                and len(link[2]) == 519
                and step["proof"] == hx(keccak(path)),
                "public ancestry",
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
                33,
            )
            reply = encode([STATE], [selected])
            observation = encode([OBS], [(selected, slot + 16, through, s[11])])
            digest = keccak(observation)
            logs.extend(
                [
                    event(
                        ctl,
                        f"Remembered(bytes32,bytes32,{OBS})",
                        [root, digest],
                        observation,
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
                    {"from": 0, "to": slot, "root": hx(root), "commitment": hx(digest)}
                ],
                "observation",
            )
            probes = [
                arguments(row["action"].split(".")[-1], d) for row, d in frames[-6:]
            ]
            check(
                probes
                == [
                    (payload,),
                    (payload,),
                    (payload, bytes([1, 0])),
                    (payload, path[:-1]),
                    (payload, path),
                    (payload, path),
                ],
                "terminal controls",
            )
        else:
            check(s[12] != bytes(32) and through // 288 == slot // 288, "handover")
            logs.extend(
                [
                    event(
                        ctl,
                        "Authorized(uint32,bytes32,bytes32)",
                        [word(day + 1), s[12], root],
                        b"",
                    ),
                    event(
                        ctl,
                        "Handover(uint32,bytes32,bytes32)",
                        [word(day + 1), root, s[12]],
                        b"",
                    ),
                ]
            )
        result(r, logs, reply)
        history.append(
            {
                "block": r["number"],
                "slot": slot,
                "target": hx(target),
                "root": hx(root),
                "through": through,
                "support": hx(last),
                "roster": hx(authority),
                "credited": totals,
                "denominator": step["tally"][1:],
            }
        )
        prior, old, authority = root, slot, s[12]
    return history
