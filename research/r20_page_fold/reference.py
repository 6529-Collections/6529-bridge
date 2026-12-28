"""Reference over ordered native records and signed inputs from two sealed histories."""

import json
from dataclasses import dataclass

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_directory.check import PINS, read
from tools.r19.compact import LINK

FIRST = 20746
KID = keccak(b"6529.KeyId.v1")
LEAF = keccak(b"6529.ChainRosterLeaf.v1")
NODE = keccak(b"6529.MerkleSumNode.v1")
ROOT = keccak(b"6529.ChainRosterRoot.v1")


def word(n):
    return n.to_bytes(32, "big")


def reduce_level(entries):
    while len(entries) > 1:
        nxt = []
        for i in range(0, len(entries) - 1, 2):
            a, x = entries[i]
            b, y = entries[i + 1]
            check(x + y < 2**64, "sum overflow")
            nxt.append((keccak(NODE + a + word(x) + b + word(y)), x + y))
        entries = nxt + (entries[-1:] if len(entries) % 2 else [])
    return entries[0]


def identities(pairs):
    check(len(pairs) % 80 == 0, "pair shape")
    return [
        (keccak(KID + word(4) + keccak(pairs[i : i + 48])), pairs[i + 48 : i + 80])
        for i in range(0, len(pairs), 80)
    ]


def order(bindings):
    return b"".join(
        i.to_bytes(2, "big")
        for i in sorted(range(len(bindings)), key=lambda k: bindings[k][1])
    )


@dataclass(frozen=True)
class Daily:
    day: int
    rows: bytes
    root: bytes
    w: int
    x: int
    f: int

    @property
    def n(self):
        return len(self.rows) // 9


def opening(day, bindings, rows):
    leaves = []
    x = f = 0
    n = len(bindings)
    check(1 <= n <= 1024 and len(rows) == n * 9, "length")
    for i, (key, account) in enumerate(bindings):
        j = i * 9
        weight = int.from_bytes(rows[j : j + 8], "big")
        flags = rows[j + 8]
        check(flags <= 2, "first/active")
        x += weight if flags == 2 else 0
        f += weight if flags == 1 else 0
        leaf = keccak(
            LEAF + key + account + word(weight) + word(flags == 1) + word(flags == 2)
        )
        leaves.append((leaf, weight))
    top, w = reduce_level(leaves)
    check(
        w > 0
        and (top, w)
        == reduce_level([reduce_level(leaves[j : j + 32]) for j in range(0, n, 32)]),
        "page fold",
    )
    root = keccak(ROOT + word(day) + word(n) + top + word(w) + word(x) + word(f))
    return Daily(day, rows, root, w, x, f)


def vectors(base, n):
    b, s = PINS[n]
    build = json.loads(read(base / f"c{n}/build.json", b))
    folder = base / f"direct{n}"
    summary = json.loads(read(folder / "summary.json", s))
    check(summary["build"] == build and build["seats"] == n, "profile")
    folder /= "reuse"
    doc = json.loads(read(folder / "run.json", summary["cases"]["reuse"]["receipts"]))
    pages = []
    expected = {}
    datasets = []
    pairs = None
    for rec in doc["receipts"]:
        if not rec["accepted"]:
            continue
        action = rec["action"]

        def call(sig, rec=rec):
            number = rec["number"]
            check(
                type(number) is int and rec["dataFile"] == str(number) + ".bin",
                "file number",
            )
            data = read(folder / rec["dataFile"], rec["sha256"])
            check(data[:4] == keccak(sig.encode())[:4], "selector")
            ts = sig[:-1].split("(")[1].split(",")
            args = decode(ts, data[4:])
            check(encode(ts, args) == data[4:], "call shape")
            return args

        if action == "R20Medium.stage":
            (page,) = call("stage(bytes)")
            check(len(page) == 32 * 176 and pairs is None, "stage")
            pages.append(page)
        elif action == "R20Medium.register":
            check(pairs is None, "one directory per fixture")
            pairs, positions = call("register(bytes,bytes)")
            check(
                len(pairs) == 80 * n
                and pairs
                == b"".join(
                    page[i : i + 80] for page in pages for i in range(0, len(page), 176)
                ),
                "page identities",
            )
            bindings = identities(pairs)
            check(
                all(bindings[i][0] > bindings[i - 1][0] for i in range(1, n))
                and positions == order(bindings),
                "native orders",
            )
        elif action == "R20Medium.install":
            day, digest, rows = call("install(uint32,bytes32,bytes)")
            check(
                day == FIRST + len(datasets)
                and len(datasets) < 20
                and digest == keccak(pairs),
                "install",
            )
            datasets.append(rows)
        elif action == "R20Medium.reuse":
            _, _, rows = call("reuse(bytes,bytes,bytes)")
            check(20 <= len(datasets) < 22, "pair opening")
            datasets.append(rows)
        elif action in ("R20Medium.handover", "R20Medium.catchUp"):
            fix = action == "R20Medium.handover"
            packet = call("handover(bytes)" if fix else "catchUp(bytes,bytes)")[0]
            links, rows, memo, start, stop = decode(
                [LINK + "[]", "bytes", "bytes", "uint8", "uint8"], packet
            )
            check(len(links) == 1 and not memo and (start, stop) == (0, 7), "packet")
            fields = links[0][0][1]
            index = fields[2] // 288
            check(
                datasets[index] == rows
                and expected.setdefault(index, fields[11]) == fields[11],
                "signed current",
            )
            if fix:
                check(fields[2] % 288 == 264 and index + 1 not in expected, "handover")
                expected[index + 1] = fields[12]
            else:
                check(fields[2] == 6064, "terminal")
    check(len(datasets) == len(expected) == 22, "daily lists")
    days = [opening(FIRST + i, bindings, rows) for i, rows in enumerate(datasets)]
    check(all(d.root == expected[i] for i, d in enumerate(days)), "native roots")
    return pages, pairs, days


def tails(pairs):
    keys = identities(pairs)
    sizes = (
        1,
        2,
        3,
        5,
        16,
        31,
        32,
        33,
        47,
        63,
        64,
        65,
        95,
        97,
        129,
        223,
        255,
        257,
        511,
        513,
        769,
        993,
        1023,
    )
    days = []
    for n in sizes:
        rows = bytearray()
        for j in range(n):
            weight = 2**64 - 1 if n == 1 else (0 if j % 7 == 1 else 11 + j * j + 19 * n)
            rows.extend(weight.to_bytes(8, "big"))
            rows.append((j + n) % 3)
        days.append(opening(FIRST + 22 + len(days), keys[:n], bytes(rows)))
    return days
