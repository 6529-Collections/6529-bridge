"""Authenticate one packed prefix and expose compact.Builder-compatible history bytes."""

import json
from bisect import bisect_right
from dataclasses import dataclass
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from struct import unpack_from

from eth_hash.auto import keccak

from reader.codec import check
from tools.r19 import native_relay as wire
from tools.r19.compact import hx
from tools.r19.sepolia import raw

from .ce import EMPTY, block_root, context, leaf
from .tree import Tree

LIMIT = 367 * 2880
INPUTS = "f14f6761ea67ea75c4f7cf9ea065ac0eae9a2f8c3c2d0ddc54148699215b6691"
START = "781c3cf7321e19de99b3fc0ebb0c1ea1df1d86be516af303febcccf4f9456f86"
STOCK_NETWORK = "0x8a4e3ca14427c6fac52951523e5332a342d3de21afad5b2a3e742a0dafb8fbbb"
FORMAT = b"stock-index-v1\x00"
PROFILES = {
    "y": ("stock6529y", STOCK_NETWORK, INPUTS, START),
    "z": (
        "stock6529z",
        "0xd7d35c9da9472b612c14ddf1a52433af2728af2e7f9c5cf9a2fad3b0a34f0377",
        "b68785ba642802509cbbde853f4f00494112f1055173cb8dd0f817fd71afb428",
        "239edf575b12c5f9545793701b845762e02ded7e591797c8ea03c9f1bd01b3a2",
    ),
}


@dataclass(frozen=True)
class Pin:
    slot: int
    tip_sha256: str
    profile: str = "y"

    def __post_init__(self):
        check(self.profile in PROFILES, "unrecognized stock profile")
        check(
            type(self.slot) is int and 1 <= self.slot <= LIMIT, "unsupported stock slot"
        )
        check(
            isinstance(self.tip_sha256, str)
            and len(self.tip_sha256) == 64
            and all(c in "0123456789abcdef" for c in self.tip_sha256),
            "expected SHA-256",
        )

    def read(self, directory):
        b = (directory / "tips" / f"{self.slot}.json").read_bytes()
        check(
            0 < len(b) <= 1 << 20 and sha256(b).hexdigest() == self.tip_sha256,
            "unrecognized sealed tip",
        )
        tip = json.loads(b)
        check(
            tip["slot"] == self.slot
            and tip["slotMs"] == 30000
            and type(tip["height"]) is int
            and 1 <= tip["height"] <= self.slot
            and tip.get("gaps", self.slot - tip["height"]) == self.slot - tip["height"],
            "wrong stock clock",
        )
        check(
            all(
                len(raw(tip[k])) == 32
                for k in ("head", "network", "genesisRoot", "historySha256")
            ),
            "expected 32-byte commitment",
        )
        if (
            self.profile == "z"
            or tip.get("name") in ("stock6529y", "stock6529z")
            or "inputsSha256" in tip
            or any(tip["network"] == p[1] for p in PROFILES.values())
        ):
            manifests(directory, tip, self.profile)
        return tip


def manifests(directory, tip, profile="y"):
    name, network, inputs, expected_start = PROFILES[profile]
    check(tip.get("name") == name, "different stock profile")
    files = (directory / "INPUTS.json").read_bytes()
    start = (directory / "BOOTSTRAP.json").read_bytes()
    check(
        sha256(files).hexdigest() == tip["inputsSha256"]
        and sha256(start).hexdigest() == tip["bootstrapSha256"],
        "different input manifest",
    )
    check(tip["inputsSha256"] == inputs, "different preselected stock inputs")
    group, anchor = json.loads(files), json.loads(start)
    check(
        group["files"]["BOOTSTRAP.json"] == tip["bootstrapSha256"]
        and anchor["testOnly"] is True
        and group["name"] == anchor["name"] == tip["name"] == name
        and anchor["network"] == tip["network"] == network
        and group["genesisRoot"] == anchor["genesisRoot"] == tip["genesisRoot"]
        and group["slotMs"] == anchor["slotMs"] == tip["slotMs"],
        "wrong stock provenance",
    )
    encoded = (directory / "rows/profile.json").read_bytes()
    check(
        sha256(encoded).hexdigest()
        == group["files"]["rows/profile.json"]
        == tip["profileSha256"],
        "different pinned profile",
    )
    p = json.loads(encoded)
    initial = (
        raw(p["genesisFilesRoot"]),
        raw(p["activationId"]),
        raw(p["anchorRoot"]),
        raw(p["releaseSha256"]),
        tuple(raw(r["activatedRoot"]) for r in p["schedule"]),
        raw(p["anchorHeader"]),
        wire.state(p["anchorState"]),
    )
    check(
        wire.pin(initial).hex() == expected_start
        and p["anchorRoot"] == tip["genesisRoot"],
        "different stock ABI start",
    )


def take(f, size):
    data = f.read(size)
    check(len(data) == size, "truncated packed input")
    return data


def number(data, h):
    return unpack_from(">Q", data, 8 * (h - 1))[0]


def prefix(directory, name, width, pins):
    hasher = sha256()
    with (directory / (name + ".bin")).open("rb") as f:
        data = take(f, pins[-1]["height"] * width)
    offset = 0
    for tip in pins:
        end = tip["height"] * width
        hasher.update(memoryview(data)[offset:end])
        check(
            hasher.hexdigest() == tip[name + "Sha256"], "different " + name + " prefix"
        )
        offset = end
    return data


def scan(path, tips, offsets, slots, leaves):
    """Stream signed envelopes once and verify every selected prefix boundary."""
    network = raw(tips[0]["network"])
    parent = raw(tips[0]["genesisRoot"])
    digests = bytearray()
    history = sha256()
    offset = last = height = 0
    with path.open("rb") as f:
        for tip in tips:
            check(
                tip["height"] > height
                and raw(tip["network"]) == network
                and tip["genesisRoot"] == tips[0]["genesisRoot"],
                "nonextending prefix",
            )
            for h in range(height + 1, tip["height"] + 1):
                check(number(offsets, h) == offset, "noncanonical offset")
                length = take(f, 8)
                n = int.from_bytes(length, "big")
                check(568 <= n <= 65536, "noncanonical block length")
                block = take(f, n)
                history.update(length)
                history.update(block)
                digests.extend(sha256(block).digest())
                c = context(block, h)
                check(
                    block[8:40] == network and block[60:92] == parent, "wrong ancestor"
                )
                slot = int.from_bytes(c[:8], "big")
                check(slot > last and slot == number(slots, h), "wrong slot")
                check(
                    leaf(h, c) == leaves[(h - 1) * 32 : h * 32],
                    "different history leaf",
                )
                parent = block_root(block)
                offset += n + 8
                last = slot
            check(
                last == tip["slot"]
                and parent == raw(tip["head"])
                and tip.get("packedBytes", offset) == offset
                and history.digest() == raw(tip["historySha256"]),
                "different signed prefix",
            )
            height = tip["height"]
    return bytes(digests), offset


class Index:
    """No cursor. Distinct readers can use the same verified immutable data."""

    def __init__(self, directory, pin, tip, offsets, slots, digests, size, tree):
        self.directory = directory
        self.pin = pin
        self.tip = tip
        self.height = tip["height"]
        self._offsets = offsets
        self._slots = slots
        self._digests = digests
        self.size = size
        self._tree = tree

    @classmethod
    def open(cls, directory, pin, *, earlier=()):
        directory = Path(directory)
        tips = [p.read(directory) for p in (*earlier, pin)]
        check(
            all(
                a["height"] < b["height"]
                and a.get("inputsSha256") == b.get("inputsSha256")
                for a, b in pairwise(tips)
            ),
            "unordered tips",
        )
        offsets = prefix(directory, "offsets", 8, tips)
        slots = prefix(directory, "slots", 8, tips)
        leaves = prefix(directory, "leaves", 32, tips)
        digests, size = scan(directory / "blocks.bin", tips, offsets, slots, leaves)
        return cls(
            directory, pin, tips[-1], offsets, slots, digests, size, Tree(leaves)
        )

    def slot(self, h):
        check(type(h) is int and 0 <= h <= self.height, "invalid height")
        return number(self._slots, h) if h else 0

    def at_or_before(self, slot):
        check(type(slot) is int and 0 <= slot <= self.pin.slot, "slot outside prefix")
        return bisect_right(range(1, self.height + 1), slot, key=self.slot)

    def block(self, h):
        check(type(h) is int and 1 <= h <= self.height, "invalid block height")
        pos = number(self._offsets, h)
        end = number(self._offsets, h + 1) if h < self.height else self.size
        check(568 <= end - pos - 8 <= 65536, "invalid index offset")
        with (self.directory / "blocks.bin").open("rb") as f:
            f.seek(pos)
            check(
                int.from_bytes(take(f, 8), "big") == end - pos - 8,
                "changed block length",
            )
            block = take(f, end - pos - 8)
        check(
            sha256(block).digest() == self._digests[32 * (h - 1) : 32 * h],
            "changed block bytes",
        )
        return block

    def root(self, end):
        return self._tree.root(end)

    def history(self, start, end, tx_history_acc=None):
        """Open height start+1 under the prefix ending at height end."""
        siblings = self._tree.siblings(start, end)
        if tx_history_acc is not None:
            check(self.root(end) == tx_history_acc, "wrong transaction history root")
        c = context(self.block(start + 1), start + 1)
        return (
            b"\x01\x01"
            + c
            + EMPTY
            + bytes(4)
            + bytes([len(siblings)])
            + b"".join(siblings)
        )

    def history_for(self, start, end, state):
        """Additionally bind the canonical, fully opened end state to the header."""
        encoded = raw(state) if isinstance(state, str) else state
        check(keccak(encoded) == self.block(end)[220:252], "wrong state commitment")
        fields = wire.state(hx(encoded))
        check(fields[2] == end, "wrong end height")
        return self.history(start, end, fields[15])

    def save(self, path):
        """Return a digest to pin independently for an offline second reader."""
        checksum = sha256()
        with Path(path).open("xb") as f:
            for part in (
                FORMAT,
                bytes.fromhex(self.pin.tip_sha256),
                self.size.to_bytes(8, "big"),
                self._offsets,
                self._slots,
                self._digests,
                *self._tree.levels,
            ):
                f.write(part)
                checksum.update(part)
        return checksum.hexdigest()

    @classmethod
    def load(cls, directory, pin, path, digest):
        """Reuse an index from a trusted scan. Validate any block read against it."""
        directory = Path(directory)
        tip = pin.read(directory)
        n = tip["height"]
        checksum = sha256()
        with Path(path).open("rb") as f:

            def read(size):
                data = take(f, size)
                checksum.update(data)
                return data

            check(
                read(len(FORMAT)) == FORMAT and read(32).hex() == pin.tip_sha256,
                "different index identity",
            )
            size = int.from_bytes(read(8), "big")
            offsets, slots, digests = read(n * 8), read(n * 8), read(n * 32)
            levels = []
            while n:
                levels.append(read(n * 32))
                n //= 2
            check(
                not f.read(1) and checksum.hexdigest() == digest, "wrong index digest"
            )
        for name, data in (
            ("offsets", offsets),
            ("slots", slots),
            ("leaves", levels[0]),
        ):
            check(
                sha256(data).hexdigest() == tip[name + "Sha256"],
                "different index content",
            )
        check(
            tip.get("packedBytes", size) == size
            and (directory / "blocks.bin").stat().st_size >= size,
            "missing signed prefix",
        )
        return cls(
            directory, pin, tip, offsets, slots, digests, size, Tree.restore(levels)
        )
