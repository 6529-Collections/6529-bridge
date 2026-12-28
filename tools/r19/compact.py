"""Build native finality evidence from an offline export and its state openings.

The output is an ABI test fixture. Consumers must independently pin the chosen
anchor, profile and verifier. A file from the relay cannot supply those pins.
"""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check

from . import native_relay as wire
from .sepolia import raw

POINT = f"(bytes32,{wire.STATE})"
LINK = f"({POINT},{POINT},bytes,{wire.ENTRY}[],{wire.ENTRY}[],bytes[],{wire.FRAME}[])"
PACKAGE = [wire.START, POINT, "bytes"]


def pin(start, initial, helper_code_hash):
    check(len(helper_code_hash) == 32, "helper runtime hash")
    return tag(
        "RealizedLink",
        wire.pin(start),
        keccak(encode([POINT], [initial])),
        helper_code_hash,
    )


def read(f):
    return json.loads(f.read_bytes())


def hx(v):
    return "0x" + v.hex()


def word(i):
    return i.to_bytes(32, "big")


def tag(k, *words):
    return keccak(keccak(("6529." + k + ".v1").encode()) + b"".join(words))


def point(row):
    return raw(row["fieldsHash"]), wire.state(row["state"])


def transaction_item(r):
    tr = next(
        (raw(s["root"]) for s in r["sections"] if s["id"] == 6),
        tag("BodySection", word(0), word(0)),
    )
    return raw(r["context"]), tr, len(r["txs"])


def leaf(r):
    c, tr, n = transaction_item(r)
    return keccak(
        keccak(b"6529.TxHistoryLeaf.v2")
        + word(r["height"])
        + word(r["timeMs"])
        + keccak(c)
        + tr
        + word(n)
    )


def proofkeys(t, *, slot_ms=wire.DEFAULT_SLOT_MS):
    window_start = 2 * (wire.slots_per_day(slot_ms) // 8)

    def key(kind, v):
        return hx(kind.to_bytes(2, "big") + v.to_bytes(8, "big"))

    return (
        ["0x0c1a", key(0x0C18, t - 2), key(0x0C18, t - 1), key(0x0C19, t - 1)]
        + [key(0x0C11, k) for k in range(t - 3, t)]
        + ([key(0x0C19, k) for k in range(t - 7, t - 2)] if t >= window_start else [])
    )


def justified(weight, roster):
    active = roster["x"]
    eligible = roster["w"] - roster["f"]
    return 0 <= weight <= active and 6 * weight > 2 * max(2 * active, eligible)


def preview(parent, rows, roster):
    """Screen the offline export. The contract separately checks signed data."""
    check(2 <= len(rows) <= 9, "missing or excessive suffix blocks")
    target, head = rows[0], rows[-1]
    t = target["epoch"]
    check(
        parent["epoch"] == t - 1
        and parent["justifiedEpoch"] == t - 2
        and parent["bits"] & 1
        and justified(parent["prevTargetWeight"], roster)
        and justified(parent["currTargetWeight"], roster),
        "missing ordinary justifications",
    )
    check(
        target["slot"] == 8 * t
        and target["justifiedEpoch"] == t - 1
        and target["currTargetWeight"] == 0
        and head["epoch"] == t + 1,
        "unsupported epoch starts",
    )
    seen = set()
    weight = 0
    previous = parent
    for i, block in enumerate(rows):
        last = i + 1 == len(rows)
        check(
            block["height"] == previous["height"] + 1
            and block["parent"] == previous["root"]
            and block["slot"] > previous["slot"]
            and block["epoch"] == t + int(last),
            "disconnected signed suffix",
        )
        for vote in block["votes"]:
            check(
                vote["slot"] // 8 == (t if i else t - 1)
                and vote["slot"] < block["slot"],
                "unsupported vote timing",
            )
            if not i or last:
                # Prior votes in T and votes first included in H come too
                # late for the step at their own inclusion boundary.
                continue
            for signer, index in zip(vote["keyIds"], vote["keyIndices"], strict=True):
                entry = roster["entries"][index]
                check(signer == entry["keyId"], "different voter")
                if signer in seen:
                    continue
                seen.add(signer)
                if (
                    entry["active"]
                    and not entry["first"]
                    and vote["sourceEpoch"] == t - 1
                    and vote["sourceRoot"] == target["justifiedRoot"]
                    and vote["targetRoot"] == target["root"]
                ):
                    weight += entry["weight"]
        if not last:
            check(weight == block["currTargetWeight"], "first inclusion differs")
        previous = block
    check(
        justified(weight, roster)
        and head["justifiedEpoch"] == t
        and head["justifiedRoot"] == target["root"]
        and head["finalizedEpoch"] == t - 1
        and head["finalizedRoot"] == target["justifiedRoot"],
        "missing target justification",
    )
    return weight


class Builder:
    def __init__(self, data: Path, material: Path, *, slot_ms=wire.DEFAULT_SLOT_MS):
        self.data = data
        self.material = material
        self.profile = read(self.data / "profile.json")
        self.start = wire.start(self.profile, slot_ms=slot_ms)
        self.slot_ms = slot_ms
        self.records = {
            r["epoch"]: r
            for r in (
                json.loads(line)
                for line in (self.data / "records.jsonl").read_bytes().splitlines()
            )
        }
        self.lists = {r["day"]: r for r in read(self.data / "rosters.json")}
        self.cache = {}
        self.levels = []
        self.count = 0

    def row(self, h):
        if h not in self.cache:
            r = read(self.data / f"{h}.json")
            check(r["height"] == h, "wrong exported height")
            self.cache[h] = r
        return self.cache[h]

    def extend(self, n):
        # Cache complete subtrees only. An odd tail advances unchanged.
        for height in range(self.count + 1, n + 1):
            node = leaf(self.row(height))
            index = height - 1
            k = 0
            while True:
                if k == len(self.levels):
                    self.levels.append([])
                self.levels[k].append(node)
                if index % 2 == 0:
                    break
                node = tag("MerkleNode", self.levels[k][index - 1], node)
                k += 1
                index //= 2
            self.count = height

    def history(self, old, end):
        check(0 <= old < end, "history requires a later height")
        self.extend(end)
        size = end
        p = old
        level = 0
        path = []
        partial = None
        while size > 1:

            def subtree(i, width=size, tail=partial, row=self.levels[level]):
                if i == width - 1 and tail is not None:
                    return tail
                return row[i]

            if (p ^ 1) < size:
                path.append(subtree(p ^ 1))
            if size % 2 == 1:
                partial = subtree(size - 1)
            elif partial is not None:
                partial = tag("MerkleNode", subtree(size - 2), partial)
            level += 1
            size = (size + 1) // 2
            p //= 2
        top = partial if partial is not None else self.levels[level][0]
        digest = keccak(keccak(b"6529.TxHistory.v2") + word(end) + top)
        check(
            digest == raw(self.row(end)["state"])[512:544],
            "different native transaction history",
        )
        c, tr, n = transaction_item(self.row(old + 1))
        return (
            b"\x01\x01"
            + c
            + tr
            + n.to_bytes(4, "big")
            + bytes([len(path)])
            + b"".join(path)
        )

    def anchor(self, height):
        if not height:
            return bytes(32), self.start[-1]
        r = self.row(height)
        check(
            r["slot"] % 8 == 0 and self.records[r["epoch"]]["root"] == r["root"],
            "choose a verified finalized anchor",
        )
        return point(r)

    def material_at(self, epoch):
        data = read(self.material / f"{epoch}.json")
        row = self.row(data["height"])
        check(
            row["root"] == data["root"] and row["slot"] == epoch * 8,
            "incorrect proof root",
        )
        return row, data["proofs"]

    def link(self, old, e, installed):
        check(e >= 2 and e in self.records, "missing native finalization")
        rec = self.records[e]
        selected = self.row(rec["height"])
        check(
            selected["root"] == rec["root"] and selected["height"] > old,
            "selected record must advance the accepted block",
        )
        t = e + 2
        p = read(self.material / f"p{t}.json")
        parent = self.row(p["height"])
        check(parent["root"] == p["root"] and parent["epoch"] == t - 1, "parent")
        target, base = self.material_at(t)
        head, terminal = self.material_at(t + 1)
        check(
            selected["slot"] == 8 * e
            and selected["day"] == target["day"]
            and parent["justifiedRoot"] == selected["root"],
            "unsupported direct link",
        )
        check(
            rec["seenAtHeight"] == target["height"]
            and target["finalizedRoot"] == selected["root"],
            "not a regular finality step",
        )
        proofs = [raw(p["proofs"][k]) for k in proofkeys(t, slot_ms=self.slot_ms)]
        proofs[7:7] = [raw(base["0x0c1a"]), raw(terminal["0x0c1a"])]
        rows = [self.row(h) for h in range(target["height"], head["height"] + 1)]
        preview(parent, rows, self.lists[target["day"]])
        suffix = [wire.frame(row) for row in rows]

        def new(day):
            if day in installed:
                return []
            installed.add(day)
            return wire.entries(self.lists[day])

        return (
            point(selected),
            point(parent),
            self.history(old, selected["height"]),
            new(target["day"]),
            new(head["day"]),
            proofs,
            suffix,
        )

    def encode(self, links):
        return encode([LINK + "[]"], [links])

    def make(self, old, epochs, installed):
        check(0 < len(epochs) <= 18, "wrong link count")
        pending = installed.copy()
        checkpoints = []
        for e in epochs:
            checkpoints.append(self.link(old, e, pending))
            old = self.records[e]["height"]
        encoded = self.encode(checkpoints)
        installed.update(pending)
        return encoded, old

    def package(self, old, epochs):
        data, _ = self.make(old, epochs, set())
        return encode(PACKAGE, [self.start, self.anchor(old), data])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("openings", type=Path)
    parser.add_argument("anchor_height", type=int)
    parser.add_argument("epochs", nargs="+", type=int)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--slot-ms", choices=wire.SLOT_MS, default=wire.DEFAULT_SLOT_MS, type=int)
    args = parser.parse_args()
    package = Builder(args.export, args.openings, slot_ms=args.slot_ms).package(
        args.anchor_height, args.epochs
    )
    path = args.output
    if path.exists():
        check(path.read_bytes() == package, "fixture differs from local replay")
    else:
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as stream:
            stream.write(package)
    print(path.name, len(package), sha256(package).hexdigest())


if __name__ == "__main__":
    main()
