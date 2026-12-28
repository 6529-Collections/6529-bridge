"""Independent V30/V31 Prague deltas and byte-level handoff checks."""

import rlp
from eth_abi import encode
from eth_hash.auto import keccak

from research.r20_catchup_meter.review import prague_total, publication
from research.r20_large_meter.evidence import (
    ENVELOPE,
    OBS,
    SCHEMA,
    STATE,
    describe,
    event,
    h,
    hx,
    point,
    read,
    word,
)

from .meter import check, inputs, m, transport


def ancestry(data, old, parent, state):
    """Open the exact successor in TxHistory.v2, including the genesis case."""
    height = state[2]
    check(
        0 <= old < height
        and data[:2] == bytes([1, 1])
        and len(data) >= 167
        and data[166] <= 64
        and len(data) == 167 + 32 * data[166]
        and data[34:66] == parent,
        "successor",
    )
    root = data[130:162]
    count = int.from_bytes(data[162:166], "big")
    check(count or root == h("BodySection.v1", 0, bytes(32)), "empty section")
    stamp = int.from_bytes(data[10:18], "big")
    node = h("TxHistoryLeaf.v2", old + 1, stamp, keccak(data[2:130]), root, count)
    i, width, j = old, height, 167
    while width > 1:
        if i ^ 1 < width:
            other = data[j : j + 32]
            check(len(other) == 32, "short branch")
            node = (
                h("MerkleNode.v1", other, node)
                if i % 2
                else h("MerkleNode.v1", node, other)
            )
            j += 32
        i //= 2
        width = (width + 1) // 2
    check(
        j == len(data) and h("TxHistory.v2", height, node) == state[15], "history root"
    )


def semantic(doc, frames, boot, initial):
    """Validate changed scope bytes, accepted roots and single V31 publication."""
    prepared = None
    old = 0
    anchor = prior = initial[2]
    windows = []
    for r, data in frames:
        fn = r["action"].split(".")[-1]
        if fn not in ("prepare", "handover", "catchUp") or not r["accepted"]:
            continue
        final = fn == "catchUp"
        env, *supplement = read(["bytes"] * (1 + int(final)), data[4:])
        links, weights, memo, start, stop = read(ENVELOPE, env)
        if fn == "prepare":
            check(
                prepared is None and not memo and (start, stop) == (0, 4),
                "opening window",
            )
            prepared = r, links, weights
            continue
        p, prior_links, prior_weights = prepared
        prepared = None
        check(
            links == prior_links
            and weights == prior_weights
            and p["seat"] == r["preview"] != r["seat"]
            and (start, stop) == (4, 8),
            "relay handoff",
        )
        (link,) = links
        root, state = point(link[0])
        s = link[0][1]
        slot = s[2]
        day = 20746 + slot // 288
        frontier = doc["frontiers"][len(windows)]
        check(
            frontier["slot"] == slot
            and frontier["from"] == old
            and hx(root) == frontier["root"]
            and frontier["published"] == (slot if final else 0),
            "frontier",
        )
        ancestry(link[2], old, prior, s)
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
                    r["to"],
                    boot,
                    31,
                    prior,
                    anchor,
                    old + 23 if old else 0,
                    day,
                    s[11],
                    keccak(weights),
                    keccak(encode([ENVELOPE[0]], [links])),
                ],
            )
        )
        tag = keccak(scope + word(4) + keccak(memo))
        expected = event(
            m.raw(r["to"]),
            "Prepared(bytes32,uint8,bytes32,bytes)",
            [scope, word(4), tag],
            encode(["bytes"], [memo]),
        )
        check(p["logsHash"] == hx(keccak(rlp.encode([expected]))), "V31 preparation")
        windows.append(
            {
                "slot": slot,
                "scope": hx(scope),
                "tag": hx(tag),
                "preparer": p["seat"],
                "completer": r["seat"],
                "root": hx(root),
                "roster": hx(s[11]),
            }
        )
        prior, old = root, slot
        if final:
            (path,) = supplement
            ancestry(path, 0, anchor, s)
            check(
                len(path) == 583
                and len(link[2]) == 519
                and frontier["proof"] == hx(keccak(path)),
                "public history",
            )
            target = describe(link[-1][0])[1]
            last = describe(link[-1][-1])[1]
            parent = point(link[1])[0]
            selected = (
                s[0],
                root,
                state,
                s[4],
                slot,
                s[2],
                s[3],
                s[1],
                s[-1],
                s[11],
                target,
                31,
            )
            observed = encode([OBS], [(selected, slot + 16, slot + 23, s[11])])
            commitment = keccak(observed)
            ctl = m.raw(r["to"])
            events = [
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
                    word(slot + 23) + b"".join(word(x) for x in frontier["tally"]),
                ),
                event(
                    ctl,
                    f"Remembered(bytes32,bytes32,{OBS})",
                    [root, commitment],
                    observed,
                ),
                event(
                    ctl,
                    "Advanced(bytes32,uint64,bytes32,uint64)",
                    [root, word(slot)],
                    state + word(s[3]),
                ),
            ]
            check(
                hx(keccak(rlp.encode(events))) == r["logsHash"]
                and hx(keccak(encode([STATE], [selected]))) == r["returnHash"],
                "final output",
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
                "archive",
            )
    check(prepared is None and len(windows) == 22 and old == 6064, "missing terminal")
    return windows


def delta(doc, frames, gaps):
    old, prague, empty = transport.inputs()
    check(gaps == empty and doc["frontiers"] == old["frontiers"], "different ancestry")
    changes = {}
    code = {}
    for (previous, a), (now, b) in zip(prague, frames, strict=True):
        different = sorted(k for k, v in previous.items() if now[k] != v)
        check(
            set(different)
            <= {
                "tx",
                "block",
                "timestamp",
                "returnHash",
                "logsHash",
                "size",
                "nonzero",
                "gas",
                "sha256",
                "calldata",
            },
            "changed verdict or relay",
        )
        n = now["number"]
        terminal = n == 123
        if now["contract"]:
            name = now["action"].split(".")[0]
            if a != b:
                if name == "R20Medium":
                    check(a[-2016:] == b[-2016:], "changed bootstrap arguments")
                code[name] = {
                    "initDelta": len(b) - len(a),
                    "runtimeV30": old["runtime"][name],
                    "runtimeV31": doc["runtime"][name],
                }
        else:
            check(
                a == b
                and ("logsHash" in different)
                == (terminal or now["action"] == "R20Medium.prepare")
                and ("returnHash" in different) == terminal,
                "post-deploy input or output",
            )
        changes[str(n)] = {
            "fields": different,
            "gasDelta": now["gas"] - previous["gas"],
            "timeDelta": now["timestamp"] - previous["timestamp"],
        }
    boot, initial, *_ = read(SCHEMA, frames[13][1][-2016:])
    check(
        boot.hex() == transport.ANCHOR
        and boot == keccak(encode([SCHEMA[1]], [initial])),
        "wrong start",
    )
    publication(old, prague, boot, initial)
    windows = semantic(doc, frames, boot, initial)
    grouped = {}
    for name in sorted({r["action"].split(".")[-1] for r, _ in frames}):

        def summarize(packets, verdict, name=name):
            return prague_total(
                [
                    r
                    for r, d in packets
                    if r["action"].endswith("." + name) and r["accepted"] == verdict
                ]
            )

        grouped[name] = {
            k: {"v30": summarize(prague, v), "v31": summarize(frames, v)}
            for k, v in (("accepted", True), ("refused", False))
        }
    return {
        "baseline": transport.PIN,
        "current": doc["costs"],
        "previous": old["costs"],
        "methods": grouped,
        "changedCode": code,
        "calls": changes,
        "windows": windows,
        "v30": old["publications"][0],
        "v31": doc["publications"][0],
    }


if __name__ == "__main__":
    from .meter import priority

    priority()
    result = delta(*inputs())
    print(
        "verified",
        len(result["windows"]),
        "windows and both history paths",
        result["v31"],
    )
