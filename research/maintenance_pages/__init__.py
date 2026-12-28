"""Offline, byte-preserving transport for the two pinned synthetic Proofnic captures."""

import time
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from struct import unpack_from

from eth_hash.auto import keccak

from reader.codec import array, blob, check, fields, num, parse, uint
from research.stock_index.ce import BODY, CONTEXT, HEADER, block_root

NETWORK = bytes.fromhex(
    "1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b"
)
GENESIS = bytes.fromhex(
    "9d04b4c968dd5f805d01713089b231fafffbcfd92094bca69c1bf38bc33e6f4a"
)
LIMIT = 16
PAUSE = 1.09


@dataclass(frozen=True)
class Pin:
    height: int
    record_sha: str
    blocks_sha: str
    tip: int
    tip_root: str
    support_sha: str


# The block digests include every CE byte, including the signature and the body.
# These independent reference captures only cover this synthetic Rules 1–18 grid.
OLD = Pin(
    1895,
    "67e775c398668b0562e5d7b06b0352ca54233122b77291f61cea262ff3308cce",
    "6ec2f8edfc006167ea75a834b073ab24454edb0f9264e81ab798f0e24a8d87f0",
    1911,
    "733ff199c5337d4d6045375ae330e676c0276bb68b8f95abe3eac2c3572903bb",
    "cd4500be627ff11affa9e1d03d5bd0499856719c687a66951441b64eaaade47c",
)
NEW = Pin(
    4911,
    "5cbc87f55dbba961152b1db14804a6cda0bd35df841cce1a12c33005c29f331e",
    "9447a24b70b4bd6765cc99fffaca5a4d4597afb1e422943ed804ad60b31347ea",
    4930,
    "ff350788fe47be0256e650ea1185d810a1ed2a1e0fa39ee523dcc326008ea998",
    "92de5750d73d4465ed4885608744b58b2980b3f87f0f499493700ebb3ad97c66",
)


class TemporaryUnavailable(Exception):
    """The caller explicitly identified a temporary absence of local history."""


@dataclass
class Status:
    attempts: int = 0
    retries: int = 0
    retained_pages: int = 0
    retained_blocks: int = 0
    fetched_pages: int = 0
    fetched_blocks: int = 0
    support_pages: int = 0
    support_blocks: int = 0
    complete: bool = False


class Reader:
    """fetch(first, count, absolute_deadline) returns one untouched JSONL line.

    The transport must enforce the supplied monotonic deadline itself. The
    consumer also refuses responses that arrive late. No command runs here.
    """

    def __init__(
        self, fetch, deadline, *, now=time.monotonic, sleep=time.sleep, retries=1
    ):
        check(
            type(retries) is int and 0 <= retries <= 2 and isfinite(deadline),
            "invalid read budget",
        )
        self.fetch, self.deadline, self.retries = fetch, deadline, retries
        self.now, self.sleep = now, sleep
        self.finished = now()
        self.status = Status()

    def read(self, first, count):
        check(1 <= uint(first) and 1 <= uint(count) <= LIMIT, "bad page request")
        for attempt in range(self.retries + 1):
            # Wait from completion, including after a failed command. Round up
            # slightly so floating point subtraction cannot shorten the pause.
            due = self.finished + PAUSE + 0.000001
            clock = self.now()
            if clock < self.finished or max(due, clock) >= self.deadline:
                raise TimeoutError("no time for a page")
            if clock < due:
                self.sleep(due - clock)
            start = self.now()
            if not due <= start < self.deadline:
                raise TimeoutError("invalid start time")
            self.status.attempts += 1
            try:
                line = self.fetch(first, count, min(self.deadline, start + 10))
            except TemporaryUnavailable:
                if attempt == self.retries:
                    raise
                self.status.retries += 1
                continue
            finally:
                self.finished = self.now()
                if not start <= self.finished < min(self.deadline, start + 10):
                    raise TimeoutError("late page")
            return line


@dataclass(frozen=True)
class Archive:
    record: bytes
    pages: tuple
    support: tuple


def _record(raw, pin):
    check(type(raw) is bytes and len(raw) < 4096, "record size")
    row = parse(raw)
    fields(row, "record")
    value = blob(row["record"], 1092)
    check(
        sha256(value).hexdigest() == pin.record_sha
        and num(value[96:104]) == pin.height,
        "wrong frozen record",
    )
    return value


def _blocks(line, pin, record):
    check(
        type(line) is bytes
        and len(line) <= 65536
        and line.endswith(b"\n")
        and line.count(b"\n") == 1,
        "expected one complete page",
    )
    row = parse(line)
    fields(row, "record tip_height tip_root blocks")
    check(
        blob(row["record"], len(record)) == record
        and uint(row["tip_height"]) == pin.tip
        and blob(row["tip_root"]).hex() == pin.tip_root,
        "wrong local page observation",
    )
    return [blob(s, None, limit=4096) for s in array(row["blocks"], 1, LIMIT)]


class _Chain:
    def __init__(self):
        self.height, self.slot, self.root = 0, 0, GENESIS
        self.digest = sha256()

    def add(self, raw):
        check(
            len(raw) >= 568 and raw[:8] == HEADER and raw[8:40] == NETWORK,
            "wrong chain or encoding",
        )
        rule, slot, height = unpack_from(">IQQ", raw, 40)
        check(
            height == self.height + 1 and slot > self.slot and raw[60:92] == self.root,
            "wrong height, slot or parent",
        )
        size, version, count = unpack_from(">IHI", raw, 316)
        offset = 422 + 25 * count
        body = raw[offset:]
        check(
            count <= 8
            and version == 1
            and size == len(body)
            and size >= 146
            and body[:4] == BODY
            and 1 <= num(body[4:8]) <= 6
            and body[8:18] == CONTEXT,
            "wrong block framing",
        )
        check(
            rule == min(18, 1 + slot // 288)
            and unpack_from(">QQQII", body, 18)
            == (
                slot,
                1792454400000 + slot * 300000,
                slot // 8,
                20746 + slot // 288,
                rule,
            )
            and body[50:114] == raw[60:124],
            "different context or rule",
        )
        self.digest.update(len(raw).to_bytes(4, "big") + raw)
        self.height, self.slot, self.root = height, slot, block_root(raw)
        self.header = raw[4:offset]

    def endpoint(self, pin, record):
        check(
            self.height == pin.height
            and self.root == record[16:48]
            and self.header == record[48:-576]
            and keccak(record[-576:]) == self.header[216:248]
            and self.digest.hexdigest() == pin.blocks_sha,
            "history differs from frozen target",
        )


def _support(chain, lines, pin, record):
    # A fresh digest covers the local continuation. Preserve the parent and
    # height of E, but do not extend the finalized page stream with this data.
    chain.digest = sha256()
    for line in lines:
        for block in _blocks(line, pin, record):
            check(chain.height < pin.tip, "support overshoot")
            chain.add(block)
    check(
        chain.height == pin.tip
        and chain.root.hex() == pin.tip_root
        and chain.digest.hexdigest() == pin.support_sha,
        "different local continuation",
    )


def resume(previous, target_record, reader, *, aligned=False):
    """Return validated bytes only after both complete streams pass.

    aligned=True refetches the short final old page with its full overlap.
    The default keeps it and requests the first unseen height instead.
    """
    first = _record(previous.record, OLD)
    target = _record(target_record, NEW)
    check(
        len(previous.pages) == 119 and len(previous.support) == 1,
        "incomplete old archive",
    )
    chain = _Chain()
    for line in previous.pages:
        last = _blocks(line, OLD, first)
        check(len(last) == min(LIMIT, OLD.height - chain.height), "wrong old page size")
        for block in last:
            chain.add(block)
    chain.endpoint(OLD, first)
    continuation = _Chain()
    continuation.height, continuation.slot, continuation.root = (
        chain.height,
        chain.slot,
        chain.root,
    )
    _support(continuation, previous.support, OLD, first)

    pages = list(previous.pages)
    overlap = last if aligned else []
    if overlap:
        pages.pop()
    status = reader.status
    check(status == Status(), "use a fresh reader")
    status.retained_pages = len(pages)
    status.retained_blocks = OLD.height - len(overlap)
    while chain.height < NEW.height:
        start = chain.height + 1 - len(overlap)
        count = min(LIMIT, NEW.height - start + 1)
        line = reader.read(start, count)
        blocks = _blocks(line, NEW, target)
        check(
            len(blocks) == count and blocks[: len(overlap)] == overlap,
            "short or different overlap",
        )
        for block in blocks[len(overlap) :]:
            chain.add(block)
        pages.append(line)
        status.fetched_pages += 1
        status.fetched_blocks += count
        overlap = []
    chain.endpoint(NEW, target)
    support = []
    for start in range(NEW.height + 1, NEW.tip + 1, LIMIT):
        count = min(LIMIT, NEW.tip - start + 1)
        line = reader.read(start, count)
        check(len(_blocks(line, NEW, target)) == count, "wrong support page length")
        support.append(line)
        status.support_pages += 1
        status.support_blocks += count
    _support(chain, support, NEW, target)
    check(reader.now() < reader.deadline, "expired before completion")
    status.complete = True
    return Archive(target_record, tuple(pages), tuple(support))


def check_ancestor(frozen_record, later):
    """Compare the older frozen E against an entirely later capture.

    A response spanning height 1895 reports the later local record. Check
    the earlier header in place without changing, clipping or retagging it.
    """
    frozen = _record(frozen_record, OLD)
    local = _record(later.record, NEW)
    chain = _Chain()
    for line in later.pages:
        for block in _blocks(line, NEW, local):
            chain.add(block)
            if chain.height == OLD.height:
                chain.endpoint(OLD, frozen)
    chain.endpoint(NEW, local)
    _support(chain, later.support, NEW, local)
    return frozen[16:48], local[16:48]
