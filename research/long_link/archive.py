"""Use the independent export as read-only input. No native signing or remote reader."""

import json
from hashlib import sha256
from types import SimpleNamespace

from eth_abi import decode, encode

from reader.codec import check
from tools.r19 import compact
from tools.r19 import native_relay as wire
from tools.r19.sepolia import raw

from .build import PIN

NATIVE = "0xdc81def0ff678e610aea42dee731532ba2deb019dad28629f56d585ef30a59c7"
HELPER = "0x4eab1959c7cd26e854b3f16a03c800fd61edfd69d52793d650a8003cf97baebf"
PRE = "398767a94ba2d41dd4c096618b34bfafbaec128f585b7df17ef4dd6ef42cb2ab"
PINS = {
    "month": (
        8952,
        "b96ae6aa8f29c132c295d984c2df801fe3da43182af3c7dca72c55405bc85fa4",
        "2acfb2eb5438bd3dc1bc3e6265c9548eed21c65c0117130ef51073432c28b97d",
        "bbbcb7734cb5d35181f29e8f10c8d031136418f3b02dc8cf6e42dc827c4e8676",
        "16d395da55105e45a3aa3fb1bbfaf60337ae6b2aaa3165d853684bdbf76755fb",
    ),
    "year": (
        105432,
        "92718c0cb60437cf7d1c00fcabc5c5d85e5cebee46caf5c51e7c8dd3c064b549",
        "da0af5e779d59421b6956f9e94aca0705fd45159d88402ecc1f937788d770190",
        "62f7108d7c2e5c9206aff9e6b67947461cfe819ee7e35bb97fff20ee0a80e66c",
        "323cf6127a3fa732eb4bfa23a3e0d5c7486a614e208277aeccc33329b3789df0",
    ),
}
HORIZONS = {"month": (1, 7, 30, 31), "year": (365, 366)}


def bootstrap(directory):
    pre = (directory / "anchor.json").read_bytes()
    check(sha256(pre).hexdigest() == PRE, "changed start anchor")
    a = json.loads(pre)
    check(
        (a["anchor"], a["initial"], a["helper"], a["dayCount"])
        == (PIN, NATIVE, HELPER, 367),
        "different deployment policy",
    )
    data = (directory / "start.abi").read_bytes()
    (start,) = decode([wire.START], data)
    check(
        encode([wire.START], [start]) == data and wire.pin(start) == raw(NATIVE),
        "wrong start ABI",
    )
    check(
        start[2] == raw(a["genesisRoot"]) and start[-1][11] == raw(a["rosterRoot"]),
        "wrong genesis",
    )
    initial = (bytes(32), start[-1])
    check(compact.pin(start, initial, raw(HELPER)) == raw(PIN), "RealizedLink mismatch")
    return SimpleNamespace(start=start, slot_ms=300000, anchor=lambda h: initial)


def pinned(source, pin):
    data = source.read_bytes()
    check(sha256(data).hexdigest() == pin, "different " + source.name)
    return data


class Archive:
    def __init__(self, start, directory, label):
        self.start = start
        self.directory = directory
        self.label = label
        p = compact.read(directory / "rows/profile.json")
        p["releaseSha256"] = "0x" + p["releaseSha256"].removeprefix("0x")
        check(
            wire.start(p, slot_ms=300000) == start.start, "profile or schedule mismatch"
        )
        self.profile = p
        height, signed, leaves, _, _ = PINS[label]
        tip = compact.read(directory / "tip.json")
        check(
            tip["historySha256"] == "0x" + signed
            and tip["leavesSha256"] == leaves
            and tip["externalPinSha256"] == PRE
            and tip["height"] == height
            and tip["name"] == p["name"] == "long6529a",
            "archive identity",
        )
        h = sha256()
        for i in range(1, height + 1):
            row = self.signed(i)
            h.update(len(row).to_bytes(8, "big"))
            h.update(row)
        check(h.hexdigest() == signed, "signed history mismatch")

    def signed(self, height):
        f = self.directory / "archive/blocks" / f"{height}.bin"
        check(422 <= f.stat().st_size <= 65536, "invalid block size")
        return f.read_bytes()


class Sparse(compact.Builder):
    """Use pinned leaf hashes with Builder.history and its native root check."""

    def __init__(self, source):
        self.source = source
        self.data = source.directory / "rows"
        self.material = source.directory / "openings"
        self.profile = source.profile
        self.slot_ms = 300000
        self.start = source.start.start
        n, _, leaves, rosters, records = PINS[source.label]
        self.records = {
            item["epoch"]: item
            for item in map(
                json.loads, pinned(self.data / "records.jsonl", records).splitlines()
            )
        }
        self.lists = {
            d["day"]: d for d in json.loads(pinned(self.data / "rosters.json", rosters))
        }
        self.leaves = pinned(source.directory / "leaves.bin", leaves)
        check(len(self.leaves) == 32 * n, "wrong leaf count")
        self.cache = {}
        self.levels = []
        self.count = 0

    def row(self, h):
        cold = h not in self.cache
        row = super().row(h)
        if cold:
            check(raw(row["raw"]) == self.source.signed(h), "different signed block")
            check(
                compact.leaf(row) == self.leaves[32 * (h - 1) : 32 * h],
                "different history leaf",
            )
            check(
                row["network"] == self.profile["network"]
                and row["rule"] == min(row["slot"] // 288 + 1, 18),
                "rule mismatch",
            )
            check(
                wire.state(row["state"])[-1] == self.start[4][row["rule"] - 1],
                "activated root mismatch",
            )
        return row

    def extend(self, n):
        for height in range(self.count + 1, n + 1):
            node = self.leaves[32 * (height - 1) : height * 32]
            i = height - 1
            k = 0
            while True:
                if k == len(self.levels):
                    self.levels.append([])
                self.levels[k].append(node)
                if i % 2 == 0:
                    break
                node = compact.tag("MerkleNode", self.levels[k][i - 1], node)
                k += 1
                i //= 2
            self.count = height
