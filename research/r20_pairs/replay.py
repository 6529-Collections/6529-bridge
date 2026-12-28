"""Two consecutive pair plans on a fixed offline archive. No native finality claim."""

from dataclasses import replace
from hashlib import sha256

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h
from reader.codec import blob, check, num, u
from research.r20.local import BOOK, open_plan, origin, remember
from research.r20.model import START, STEP, commitment, snapshot
from research.r20_bindings import compare
from research.r20_draw.__main__ import WINNER, choose, native
from research.r20_list import parse_list
from research.r20_list.codec import ENTRY
from research.r20_weights.replay import TABLE, _hex, _refuse, _runtime
from tools.r19.daily_cost import chain
from tools.r19.population import roster
from tools.r19.shs_archive import _affine
from tools.r19.shs_cost import Lab

PLAN, LIST, WEIGHTS, DRAW = "PairHandover", "PairBook", "PairWeights", "PairDraw"
IDENTITIES = ["bytes32", "bytes32", "uint32"]
# Previously verified original BLS head and opening at the cutover, for
# independent comparison only. The model's state roots are different.
SEALED = {
    1000: (
        "0x3ce724ee1ca7f3ac14043633a608e851a59925e940bbab585d0492d41b6ff0bb",
        "0xec69ddfb7c58439341433f365f14aad373cfed2011f355cc429616a3ca487e9c",
    ),
    2000: (
        "0xea7585da806eaa517e95a4ebefea2c5ff82460a5e9a1d9f30a8f6f8d5a62ebfc",
        "0x7d6c7a9a4185203d0ede9081ebc59b95e50aeb16820f31d63cfd3ba7a5770673",
    ),
    4096: (
        "0xc2e0f4d2f3598c1cbbec211fdc14eac4f2a025229678d0cbd8d534eee2ec7b34",
        "0xcc07cde481ba23c212e2b938509b897072ff642d0aff5ab03e455915ccf1bc59",
    ),
}


def bill(rows):
    return {
        "calls": len(rows),
        "gas": sum(r["gas"] for r in rows),
        "size": sum(r["size"] for r in rows),
    }


def point(t, version=2):
    c = compare(t)
    key = bytes.fromhex("0c17") + t.key[2:]
    data = {t.key: c.v2 if version == 2 else c.v1, key: t.current.ce}
    s = t.activation_slot
    snap = snapshot(t, s - 24, data, at=s - 8, through=s - 1)
    return c, snap, (snap.observed, t.current.day, snap.prove(t.key), snap.prove(key))


def install(lab, t, snapshots, seed=None, control=False):
    digests = [commitment(s.observed) for s in snapshots]
    pin = keccak(
        encode(
            ["bytes32", "bytes32", "bytes32[]"],
            [keccak(b"6529.FixedHistory.Test.v1"), t.schedule_root, digests],
        )
    )
    lab.push(BOOK, "constructor", t.schedule_root, digests)
    p = origin(lab, BOOK, pin, t.network, t.schedule_root)
    if control:
        lab.push("Handover", "constructor", p, START, STEP, 79_200_000)
    lab.push(PLAN, "constructor", p, START, STEP, 79_200_000)
    check(
        lab.call(PLAN, "schema") == bytes.fromhex("0c290002") + bytes(28),
        "wrong accessor",
    )
    args = (lab.addresses[PLAN], pin, _runtime(lab, PLAN))
    lab.push(LIST, "constructor", *args)
    lab.push(WEIGHTS, "constructor", *args, lab.addresses[LIST], _runtime(lab, LIST))
    if seed is not None:
        lab.push(
            DRAW,
            "constructor",
            lab.addresses[WEIGHTS],
            _runtime(lab, WEIGHTS),
            t.current.day,
            seed,
        )
    return pin


def flip(data, pos):
    return data[:pos] + bytes([data[pos] ^ 1]) + data[pos + 1 :]


def plan(lab, c, snap, args):
    previous, current = c.previous.roster, c.current.roster
    day = current.day
    _refuse(lab, PLAN, "open", args, "Unavailable()")
    remember(lab, snap)
    _refuse(
        lab,
        PLAN,
        "open",
        (*args[:3], flip(args[3], len(args[3]) - 1)),
        "InvalidProof()",
    )
    _refuse(lab, WEIGHTS, "open", (day, current.weights), "UnavailableTable()")
    expected = (
        c.current.pairs_hash,
        current.weights_hash,
        current.count,
        current.w,
        current.x,
        current.f,
    )
    open_plan(lab, *args, expected, seat=2, contract=PLAN, getter="pairTable")
    _refuse(lab, PLAN, "open", args, "AlreadyOpened()")
    check(
        lab.call(PLAN, "pairRoots", day) == previous.root + current.root,
        "different 0c17 roots",
    )


def chunks(r):
    rows = list(ENTRY.iter_unpack(r.entries[4:]))
    packed = b"".join(
        kid + acct + u(w) + bytes([first + 2 * active])
        for kid, _, acct, w, first, active in rows
    )
    tree = roster(r.day, packed)
    check(tree.root == r.root, "wrong page root")
    for base in range(0, r.count, 128):
        data = b"".join(
            ENTRY.pack(*row) + _affine(row[1]) for row in rows[base : base + 128]
        )
        path = tree.path(base // 128, 7) if r.count > 128 else b""
        yield base, data, u(r.x) + u(r.f) + path


def load(lab, side, current=False):
    r = side.roster
    day = r.day
    anchor = day if current else day + 1
    start = len(lab.receipts)
    for base, data, path in chunks(r):
        prefix = (anchor, current, base, r.count)
        if base == 0:
            for pos, error in (
                (0, "BadEntry()"),
                (80, "WrongRoster()"),
                (122, "InvalidPoint()"),
            ):
                _refuse(lab, LIST, "append", (*prefix, flip(data, pos), path), error)
            _refuse(lab, LIST, "append", (*prefix, data, path + b"\0"), "BadPage()")
        _refuse(lab, LIST, "identities", (day,), "Incomplete()")
        seat = 1 + (base // 128) % 2
        _, logs = lab.push(
            LIST, "append", *prefix, data, path, seat=seat, preview=3 - seat
        )
        check(bool(logs) == (base + 128 >= r.count), "premature or missing publication")
        if base == 0:
            _refuse(lab, LIST, "append", (*prefix, data, path), "BadPage()")
        check(
            num(lab.call(LIST, "progress", day)) == min(base + 128, r.count),
            "wrong progress",
        )
    check(
        decode(IDENTITIES, lab.call(LIST, "identities", day))
        == (r.root, side.pairs_hash, r.count),
        "wrong list",
    )
    for i in sorted({0, 127, 128, r.count - 1}):
        if i >= r.count:
            continue
        kid, _, acct, *_ = ENTRY.unpack_from(r.entries, 4 + 122 * i)
        check(lab.call(LIST, "pairAt", day, i) == kid + acct, "wrong pair")
    return bill(lab.receipts[start:])


def update(lab, c, fresh=False):
    side = c.current
    r = side.roster
    day = r.day
    method = "openFresh" if fresh else "open"
    _refuse(lab, WEIGHTS, method, (day, flip(r.weights, 0)), "BadWeightTable()")
    lab.push(WEIGHTS, method, day, r.weights, seat=1, preview=2)
    _refuse(lab, WEIGHTS, method, (day, r.weights), "AlreadyOpen()")
    check(
        decode(IDENTITIES, lab.call(WEIGHTS, "identities", day))
        == (r.root, side.pairs_hash, r.count)
        and decode(TABLE[2:], lab.call(WEIGHTS, "totals", day))
        == (r.count, r.w, r.x, r.f)
        and decode(["bytes"], lab.call(WEIGHTS, "packed", day)) == (r.weights,)
        and bool(num(lab.call(WEIGHTS, "fresh", day))) == fresh,
        "wrong weighted list",
    )
    return lab.receipts[-1]


def schedule(lab, t, first, expected, initial_day):
    r = t.current
    entries = list(ENTRY.iter_unpack(r.entries[4:]))
    check(
        r.w == r.x and r.f == 0 and all(e[3] > 0 and e[4:] == (0, 1) for e in entries),
        "wrong draw assumptions",
    )
    start = len(lab.receipts)
    epoch = t.activation_slot // 8
    _refuse(lab, DRAW, "batch", (r.day, initial_day, epoch - 1), "WrongWindow()")
    _refuse(lab, DRAW, "batch", (r.day, initial_day, epoch + 36), "WrongWindow()")
    _refuse(lab, DRAW, "batch", (r.day, r.day, epoch), "Incomplete()")
    results = []
    for e in range(epoch, epoch + 36):
        seed = first if e == 36 else keccak(keccak(b"ProjectedSeed") + first + u(e, 32))
        want = tuple(
            choose(
                entries, range(r.count), num(h("ChainProposer.v1", t.network, s, seed))
            )
            for s in range(8 * e, 8 * e + 8)
        )
        if e == 36:
            check(want == expected, "different archived positions")
        answer, logs = lab.push(
            DRAW, "batch", r.day, initial_day, e, seat=1 + e % 2, preview=2 - e % 2
        )
        check(
            not logs and decode([WINNER + "[8]"], answer) == (want,),
            "different scheduled draws",
        )
        results.append(answer)
    return {
        "window": bill(lab.receipts[start : start + 1]),
        "day": bill(lab.receipts[start:]),
        "positions": [p[0] for p in decode([WINNER + "[8]"], results[0])[0]],
        "answersSha256": sha256(b"".join(results)).hexdigest(),
    }


def experiment(out, t, archives):
    n = t.current.count
    # Return to the old weights for the projected third roster, keeping all pairs.
    back = replace(
        t,
        previous=t.current,
        current=parse_list(20748, t.previous.entries),
        activation_slot=576,
    )
    points = [point(t), point(back)]
    head, first = map(blob, SEALED[n])
    expected = native(
        archives,
        n,
        head,
        first,
        t.network,
        t.current,
        list(ENTRY.iter_unpack(t.current.entries[4:])),
    )
    initial = t.previous.day
    result = {"count": n, "days": {}}
    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, out)
        result["pin"] = _hex(install(lab, t, [s[1] for s in points], first))
        result["setup"] = {r["action"]: bill([r]) for r in lab.receipts}
        result["setupTotal"] = bill(lab.receipts)
        result["runtime"] = {name: _hex(_runtime(lab, name)) for name in lab.addresses}
        for info, (c, snap, args) in zip((t, back), points, strict=True):
            day = info.current.day
            plan(lab, c, snap, args)
            archive, opening = lab.receipts[-2:]
            if day == 20747:
                _refuse(
                    lab, WEIGHTS, "open", (day, info.current.weights), "Incomplete()"
                )
                result["initialList"] = load(lab, c.previous)
            table = update(lab, c)
            plan_table = bill([opening, table])
            draws = schedule(lab, info, first, expected, initial)
            result["days"][str(day)] = {
                "archive": bill([archive]),
                "plan": bill([opening]),
                "table": bill([table]),
                "planTable": plan_table,
                "draws": draws,
                "planTableWindow": plan_table["gas"] + draws["window"]["gas"],
                "planTableDay": plan_table["gas"] + draws["day"]["gas"],
                "root": _hex(info.current.root),
                "pairs": _hex(c.current.pairs_hash),
                "weights": _hex(info.current.weights_hash),
            }
            print(n, day, plan_table, draws["window"], draws["day"], flush=True)
        result["firstDayWithSetup"] = sum(
            (
                result["setupTotal"]["gas"],
                result["initialList"]["gas"],
                result["days"]["20747"]["archive"]["gas"],
                result["days"]["20747"]["planTableDay"],
            )
        )
        result["secondDayWithArchive"] = sum(
            (
                result["days"]["20748"]["archive"]["gas"],
                result["days"]["20748"]["planTableDay"],
            )
        )
        result["wholeRun"] = bill(lab.receipts)
        check(
            result["firstDayWithSetup"] + result["secondDayWithArchive"]
            == result["wholeRun"]["gas"],
            "different day totals",
        )
        result["peak"] = max(r["gas"] for r in lab.receipts)
        check(
            all(
                r["gas"] <= 16_000_000 and r["size"] <= 125_000 and r["accepted"]
                for r in lab.receipts
            ),
            "exceeded trial limits",
        )
    return result, lab.receipts
