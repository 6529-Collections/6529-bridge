"""Memory-only extension of the stock Y archive. No cache is deserialized."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check, num, parse, u
from research.stock_index import Index
from research.stock_index.ce import block_root, context, leaf
from research.stock_index.index import number, take
from research.stock_index.tree import Tree, pair
from research.stock_recovery.builder import Builder
from research.stock_refresh.producer import DAYS, SLOTS, START, sealed
from research.stock_windows import Reader, stock_start
from research.stock_windows.reader import rosters
from research.stock_windows.select import DAY, FIRST, MS
from tools.r19.sepolia import raw


def domain(pin, prior=None):
    if prior is not None:
        check(
            prior.slot >= START and prior.slot in SLOTS and prior == sealed(prior.slot),
            "unsupported preceding seal",
        )
    expected = START if prior is None else prior.slot + 24
    check(
        pin.slot == expected and pin.slot in SLOTS and pin == sealed(pin.slot),
        "unsupported profile, seal or interval",
    )


def checked_tip(root, pin, previous=None):
    domain(pin, previous.pin if previous else None)
    tip = pin.read(root)
    check(
        tip["testOnly"] is True
        and tip["height"] == pin.slot
        and tip["gaps"] == 0
        and tip["rosterCount"] == DAYS + 1,
        "unsupported history shape",
    )
    if previous is not None:
        check(previous.pin.read(root) == previous.tip, "changed preceding seal")
        for field in (
            "name",
            "network",
            "genesisRoot",
            "dailyNetwork",
            "registryDomain",
            "bootstrapSha256",
            "inputsSha256",
            "profileSha256",
            "scheduleSha256",
            "releaseSha256",
            "chainId",
            "rostersSha256",
            "slotMs",
        ):
            check(tip[field] == previous.tip[field], "changed context: " + field)
    return tip


def check_states(hashes, tip):
    for name, state in hashes.items():
        check(
            state.hexdigest() == tip[name + "Sha256"].removeprefix("0x"),
            "wrong prefix: " + name,
        )


def grow_tree(tree, tail):
    """Rehash only newly complete aligned pairs, including an old odd node."""
    check(tail and len(tail) % 32 == 0, "incomplete history leaf")
    levels = [tree.levels[0] + tail]
    while len(levels[-1]) >= 64:
        k = len(levels)
        old = tree.levels[k] if k < len(tree.levels) else b""
        row = levels[-1]
        extra = b"".join(
            pair(row[j : j + 32], row[j + 32 : j + 64])
            for j in range(2 * len(old), len(row) - 63, 64)
        )
        levels.append(old + extra)
    return Tree.restore(levels)


def extend_index(old, tip, pin, states):
    root = old.directory
    n = tip["height"] - old.height
    check(n == 24 and old.size == old.tip["packedBytes"], "different extension size")
    parts = []
    for name, width in (("offsets", 8), ("slots", 8), ("leaves", 32)):
        with (root / (name + ".bin")).open("rb", buffering=0) as f:
            f.seek(old.height * width)
            part = take(f, n * width)
        parts.append(part)
        states[name].update(part)
    offsets, slots, leaves = parts
    parent, offset = raw(old.tip["head"]), old.size
    digests = bytearray()
    with (root / "blocks.bin").open("rb", buffering=0) as f:
        f.seek(offset)
        for i in range(1, n + 1):
            h = old.height + i
            check(
                number(offsets, i) == offset and number(slots, i) == h,
                "bad tail offset or slot",
            )
            length = take(f, 8)
            size = num(length)
            check(
                568 <= size <= 65536 and offset + 8 + size <= tip["packedBytes"],
                "wrong tail frame",
            )
            data = take(f, size)
            states["history"].update(length + data)
            c = context(data, h)
            check(
                data[8:40] == raw(tip["network"])
                and data[60:92] == parent
                and num(c[:8]) == h
                and leaf(h, c) == leaves[32 * (i - 1) : 32 * i],
                "different parent, slot or history leaf",
            )
            parent = block_root(data)
            digests.extend(sha256(data).digest())
            offset += 8 + size
    check(parent == raw(tip["head"]) and offset == tip["packedBytes"], "unsealed end")
    check_states({k: states[k] for k in ("offsets", "slots", "leaves", "history")}, tip)
    return Index(
        root,
        pin,
        tip,
        old._offsets + offsets,
        old._slots + slots,
        old._digests + digests,
        offset,
        grow_tree(old._tree, leaves),
    )


def record_tail(index, states, cursors, old):
    """Hash both streams through exactly the record count in this seal."""
    tip, root = index.tip, index.directory
    entries = old.copy()
    prev = next(reversed(old)) if old else 0
    last = old[prev]["seenAtHeight"] if old else 0
    check(tip["recordCount"] > len(entries), "missing records")
    with (
        (root / "rows/records.jsonl").open("rb") as log,
        (root / "records.bin").open("rb") as frames,
    ):
        log.seek(cursors[0])
        frames.seek(cursors[1])
        for _ in range(len(old), tip["recordCount"]):
            line = log.readline(8192)
            check(line.endswith(b"\n"), "truncated observation")
            length = take(frames, 8)
            check(1042 <= num(length) <= 1242, "wrong record size")
            record = take(frames, num(length))
            states["recordList"].update(line)
            states["records"].update(length + record)
            if old:
                row = parse(line)
                e, h, seen = row["epoch"], row["height"], row["seenAtHeight"]
                check(
                    e > prev
                    and 0 < h < seen <= index.height
                    and last < seen
                    and index.slot(h) == row["slot"] == e * 8
                    and index.slot(seen) == row["seenAtSlot"],
                    "different record coordinates",
                )
                block = index.block(h)
                end = 422 + 25 * num(block[322:326])
                check(
                    sha256(record).hexdigest() == row["recordSha256"]
                    and record[:8] == u(e)
                    and num(record[8:16]) == FIRST * 86400000 + row["slot"] * MS
                    and record[16:48] == raw(row["root"]) == block_root(block)
                    and record[48:-576] == block[4:end]
                    and keccak(record[-576:]) == block[220:252]
                    and index.root(h) == record[-64:-32],
                    "unbound native record",
                )
                prev, last = e, seen
                entries[e] = row
        positions = log.tell(), frames.tell()
    if old:
        check(
            (prev, row["height"], row["root"], row["recordSha256"])
            == (
                tip["finalizedEpoch"],
                tip["finalizedHeight"],
                tip["finalizedRoot"],
                tip["recordSha256"],
            ),
            "different last record",
        )
    return positions, entries


def add_inventory(root, states, rows, names, start, height):
    """Y has no skipped slots. Never enumerate a directory containing later material."""
    for h in range(start, height + 1):
        if 72 < h % DAY < 2616:
            continue
        data = (root / "rows" / f"{h}.json").read_bytes()
        states["rows"].update(u(h) + u(len(data)) + data)
        rows[h] = sha256(data).digest()
        if h >= 32 and h % 8 == 0:
            for name in (f"{h // 8}.json", f"p{h // 8}.json"):
                data = (root / "openings" / name).read_bytes()
                states["openings"].update(
                    u(len(name)) + name.encode() + u(len(data)) + data
                )
                names[name] = sha256(data).digest()


class View(Reader):
    def __init__(self, old, index, entries, rows):
        self.stock_profile = "y"
        self.index, self.limit = index, index.height
        self.data, self.material = old.data, old.material
        self.profile, self.start = stock_start(index.directory)
        self.lists = rosters(index.directory, index.tip)
        check(
            self.start == old.start and self.lists == old.lists,
            "changed bootstrap or roster",
        )
        self.records, self._manifest = entries, rows

        # Share the cold verified window, not a chain of older full indexes.
        self.year = getattr(old, "year", old)
        self.appended = {}

    def row(self, height):
        check(
            type(height) is int and 1 <= height <= self.limit, "outside sealed heights"
        )
        if height <= self.year.limit:
            return self.year.row(height)
        if height not in self.appended:
            self.appended[height] = self._row(height)
        return self.appended[height]


class TailBuilder(Builder):
    def __init__(self, source, names):
        self.source, self.start, self.names = source, source.start, names


@dataclass
class Cache:
    source: Reader
    names: dict
    hashes: dict
    cursors: tuple

    @classmethod
    def open(cls, directory):
        directory = Path(directory).resolve(strict=True)
        pin = sealed(START)
        tip = checked_tip(directory, pin)
        source = Reader.open(directory, pin, earlier=(sealed(START - 80),))
        index = source.index
        check(index.tip == tip, "different cold seal")
        source.row = lru_cache(maxsize=16384)(source._row)
        states = {
            "offsets": sha256(index._offsets),
            "slots": sha256(index._slots),
            "leaves": sha256(index._tree.levels[0]),
            "history": sha256(),
            "recordList": sha256(),
            "records": sha256(),
            "rows": sha256(),
            "openings": sha256(),
        }
        # Recreate resumable SHA contexts from checked inputs, never from digest strings.
        with (directory / "blocks.bin").open("rb", buffering=0) as f:
            left = index.size
            while left:
                data = take(f, min(left, 1 << 20))
                states["history"].update(data)
                left -= len(data)
        cursors, _ = record_tail(index, states, (0, 0), {})
        rows, names = {}, {}
        add_inventory(directory, states, rows, names, 1, index.height)
        check(
            rows == source._manifest and len(names) == tip["openingCount"],
            "cold inventory mismatch",
        )
        check_states(states, tip)
        return cls(source, names, states, cursors)

    def advance(self, pin):
        old = self.source.index
        tip = checked_tip(old.directory, pin, old)
        check(
            self.hashes.keys()
            == {
                "history",
                "slots",
                "offsets",
                "leaves",
                "records",
                "recordList",
                "rows",
                "openings",
            }
            and len(self.names) == old.tip["openingCount"]
            and len(self.source._manifest) == old.tip["rowCount"]
            and len(self.source.records) == old.tip["recordCount"]
            and old.height == self.source.limit == old.pin.slot,
            "incomplete retained prefix",
        )
        check_states(self.hashes, old.tip)
        states = {k: value.copy() for k, value in self.hashes.items()}
        index = extend_index(old, tip, pin, states)
        cursors, entries = record_tail(index, states, self.cursors, self.source.records)
        rows, names = self.source._manifest.copy(), self.names.copy()
        add_inventory(
            index.directory, states, rows, names, old.height + 1, index.height
        )
        check_states(states, tip)
        check(
            len(rows) == tip["rowCount"] and len(names) == tip["openingCount"],
            "different inventory",
        )
        source = View(self.source, index, entries, rows)
        for h in range(old.height + 1, index.height + 1):
            source.row(h)
        return Cache(source, names, states, cursors)
