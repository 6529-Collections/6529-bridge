"""Reconstruct the roster roots and delivered event bytes from the pinned calls."""

import rlp
from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h, hx, word
from reader.codec import check, u
from research.r20.model import OBS
from research.r20_native.replay import describe
from tools.r19.compact import LINK
from tools.r19.native_relay import START
from tools.r19.native_relay import STATE as FIELDS
from tools.r19.population import roster
from tools.r19.sepolia import raw
from tools.r19.shs_cost import STATE

SCHEMA = ["bytes32", START.replace("[18]", "[20]"), "address", "address", "address"]
ABI = {
    "prepare": ["bytes"],
    "advance": ["bytes"],
    "stage": ["bytes"],
    "register": ["bytes", "bytes"],
    "install": ["uint32", "bytes32", "bytes"],
    "reuse": ["bytes"] * 3,
}
ENVELOPE = [LINK + "[]", "bytes", "bytes", "uint8", "uint8"]
ANCHOR = {
    "genesis": "0xc6dd73af363bdee03a767c632b7cea9907741b3db889800855c0ae27c9a1c20e",
    "split": "0x047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83",
}


def read(abi, data):
    args = decode(abi, data)
    check(encode(abi, args) == data, "noncanonical ABI")
    return args


def unpack(r, data):
    fn = r["action"].split(".")[1]
    abi = ABI[fn]
    check(data[:4] == keccak((fn + "(" + ",".join(abi) + ")").encode())[:4], "selector")
    return read(abi, data[4:])


def image(creation, expected, r):
    ((addr, details),) = creation.items()
    check(
        details["length"] == len(expected)
        and details["codeHash"] == hx(keccak(expected))
        and details["newAccount"],
        "code page",
    )
    check(hx(keccak(encode(["address"], [addr]))) == r["returnHash"], "returned page")
    return raw(addr)


def registry(pages, pairs, order, count):
    check(len(pages) * 32 == count and len(pairs) == 80 * count, "identity length")
    ids = []
    for page in pages:
        check(len(page) == 176 * 32, "page length")
        for j in range(32):
            row = page[j * 176 : j * 176 + 176]
            i = len(ids)
            check(pairs[80 * i : 80 * i + 80] == row[:80], "page vs register")
            ids.append(h("KeyId.v1", 4, keccak(row[:48])) + row[48:80])
    expected = sorted(range(count), key=lambda i: (ids[i][32:], ids[i][:32]))
    check(order == b"".join(u(i, 2) for i in expected), "secondary order")
    return ids


def point(p):
    fields, s = p
    state = keccak(encode(["bytes32", FIELDS], [keccak(b"6529.State.v2"), s]))
    return h("BlockRoot.v1", 1, state, fields), state


def event(address, name, topics, args):
    return (address, [keccak(name.encode()), *topics], args)


def publication(
    first, last, prior, through, boot, credentials, rows, native, history, eligibility
):
    start, link, weights = first
    finish, items, used, memo, lo, hi = last
    check(
        link == items and weights == used == rows and (lo, hi) == (4, 8) and memo,
        "split transport",
    )
    check(
        start["seat"] == finish["preview"] and finish["seat"] == start["preview"],
        "replacement",
    )
    slot = history["slot"]
    ctl = raw(start["to"])
    day = 20746 + slot // 288
    digest = keccak(encode([LINK + "[]"], [link]))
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
            [ctl, boot, 29, prior, through, day, native.root, keccak(weights), digest],
        )
    )
    tag = keccak(scope + word(4) + keccak(memo))
    prepared = event(
        ctl,
        "Prepared(bytes32,uint8,bytes32,bytes)",
        [scope, word(4), tag],
        encode(["bytes"], [memo]),
    )
    check(
        start["returnHash"] == hx(keccak(b""))
        and hx(keccak(rlp.encode([prepared]))) == start["logsHash"],
        "handoff event",
    )
    (proof,) = link
    root, state = point(proof[0])
    parent = point(proof[1])[0]
    s = proof[0][1]
    check(
        s[0] == credentials[-1][0]
        and s[-1] == credentials[4][s[1] - 1]
        and s[2] == slot == 8 * s[4]
        and s[3] == 1792454400000 + slot * 300000
        and s[11] == native.root,
        "checkpoint",
    )
    path = [describe(frame) for frame in proof[-1]]
    check(
        len(path) == 8
        and all(
            at == slot + 16 + i and prev == (path[i - 1][1] if i else parent)
            for i, (at, _, _, prev) in enumerate(path)
        ),
        "suffix continuity",
    )
    t, tip = path[0][1], path[-1][1]
    selected = s[0], root, state, s[4], slot, s[2], s[3], s[1], s[-1], s[11], t, 29
    obs = encode([OBS], [(selected, slot + 16, slot + 23, s[11])])
    check(
        finish["returnHash"] == hx(keccak(encode([STATE], [selected]))),
        "advance output",
    )
    votes, w, x, f = history["tally"]
    current = int(eligibility["current"], 16)
    tally = sum(
        int.from_bytes(rows[9 * i : 9 * i + 8], "big")
        for i in range(256)
        if (current >> i) & 1
    )
    check(
        eligibility["slot"] == slot
        and current.bit_count() == 224
        and current < 2**256
        and eligibility["stake"] == votes == tally
        and native.header[3:] == (w, x, f)
        and 6 * votes > 2 * max(2 * x, w - f),
        "voting weights",
    )
    observed = keccak(obs)
    fields = {
        "root": hx(root),
        "t": hx(t),
        "last": hx(tip),
        "roster": hx(s[11]),
        "digest": hx(digest),
        "observed": hx(observed),
    }
    check(all(history[k] == v for k, v in fields.items()), "published roots")
    logs = [
        event(
            ctl,
            "Realized(uint64,bytes32,bytes32,bytes32)",
            [word(s[4]), root],
            parent + t,
        ),
        event(
            ctl,
            "Supported(uint64,bytes32,bytes32,uint64,uint64,uint64,uint64,uint64)",
            [word(s[4] + 2), t, tip],
            word(slot + 23) + b"".join(word(v) for v in history["tally"]),
        ),
        event(ctl, f"Remembered(bytes32,bytes32,{OBS})", [root, observed], obs),
    ]
    if s[12] != bytes(32):
        logs.append(
            event(
                ctl,
                "Authorized(uint32,bytes32,bytes32)",
                [word(day + 1), s[12], root],
                b"",
            )
        )
    logs.append(
        event(
            ctl,
            "Advanced(bytes32,uint64,bytes32,uint64)",
            [root, word(slot)],
            state + word(s[3]),
        )
    )
    check(hx(keccak(rlp.encode(logs))) == finish["logsHash"], "publication events")
    return (
        root,
        s[12],
        {
            **fields,
            "slot": slot,
            "support": history["tally"],
            "memoHash": hx(keccak(memo)),
            "scope": hx(scope),
            "tag": hx(tag),
            "prepare": start["number"],
            "advance": finish["number"],
        },
    )


def reconstruct(case, report, frames, bills=None):
    boot, initial, *helpers = read(SCHEMA, frames[13][1][-63 * 32 :])
    check(
        hx(boot) == ANCHOR[case]
        and boot == keccak(encode([SCHEMA[1]], [initial]))
        and helpers == [frames[i][0]["contract"] for i in range(3)],
        "constructor",
    )
    count = 1024 if case == "genesis" else 256
    authorized = {20746: initial[-1][11]}
    prior, through = initial[2], 0
    registry_keys = None
    pages = []
    addresses = []
    trajectory = []
    installed = {}
    pending = None
    for i, (r, data) in enumerate(frames):
        if not r["to"]:
            continue
        args = unpack(r, data)
        fn = r["action"].split(".")[1]
        if not r["accepted"]:
            continue
        if fn == "stage":
            page = args[0]
            pages.append(page)
            if bills:
                code = bytearray([0])
                for pos in range(0, len(page), 176):
                    code += (
                        h("KeyId.v1", 4, keccak(page[pos : pos + 48]))
                        + page[pos + 48 : pos + 176]
                    )
                addresses.append(image(bills[i]["contracts"], code, r))
        elif fn == "register":
            pairs, order = args
            check(registry_keys is None, "duplicate register")
            registry_keys = registry(pages, pairs, order, count)
            if bills:
                image(
                    bills[i]["contracts"],
                    bytes(1) + u(count, 2) + b"".join(addresses) + order,
                    r,
                )
        elif fn in ("install", "reuse"):
            if fn == "install":
                day, identity, weights = args
                check(identity == keccak(pairs), "wrong identity set")
            else:
                day = max(authorized)
                weights = args[2]
            check(day not in installed and len(weights) == count * 9, "weight table")
            packed = b"".join(
                row + weights[9 * j : 9 * j + 9] for j, row in enumerate(registry_keys)
            )
            native = roster(day, packed)
            check(
                native.root == authorized[day],
                "not authorized by previous selected block",
            )
            installed[day] = weights, native
        else:
            links, rows, memo, start, stop = read(ENVELOPE, args[0])
            if fn == "prepare":
                check(
                    not pending and not memo and (start, stop) == (0, 4), "stage order"
                )
                pending = r, links, rows
            else:
                j = len(trajectory)
                history = report["history"][j]
                slot = history["slot"]
                day = 20746 + slot // 288
                prior, following, row = publication(
                    pending,
                    (r, links, rows, memo, start, stop),
                    prior,
                    through,
                    boot,
                    initial,
                    *installed[day],
                    history,
                    report["eligibility"][j],
                )
                trajectory.append(row)
                pending = None
                through = slot + 23
                if following != bytes(32):
                    check(day + 1 not in authorized, "duplicate successor")
                    authorized[day + 1] = following
    check(
        len(trajectory)
        == len(report.get("history", []))
        == (0 if case == "genesis" else 23)
        and pending is None,
        "incomplete",
    )
    check(len(installed) == (1 if case == "genesis" else 22), "weight count")
    return {
        "bootstrap": hx(boot),
        "genesis": hx(initial[2]),
        "identity": hx(keccak(pairs)),
        "initialRoster": hx(authorized[20746]),
        "tables": len(installed),
        "selected": hx(prior),
        "windows": trajectory,
    }
