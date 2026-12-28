"""Deliver bounded evidence pages over a private socket pair with one interruption."""

import gzip
import socket
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
from time import perf_counter, sleep

import rlp

from ethproof import sepolia_status as status
from ethproof.receipts import _rlp
from reader.codec import check
from research.ready_snapshot.replay import WITNESS

PAGE = 8192
EXECUTION = (160887, "df6fa92e1bd6b9c53bbf43660914061fcf025605ecff5542d98af760d3af7bca")
BEACON = (3477, "07f9c8f9f99270e2407bb0a145dee9ad1063148934b6acf96c158a3e4ccdc6ed")


def same(raw, expected):
    check((len(raw), sha256(raw).hexdigest()) == expected, "different archival object")


def load():
    """Publisher fixture. Execution headers and inclusion proofs can precede finality."""
    check(sha256(status.FILE.read_bytes()).hexdigest() == WITNESS, "different archive")
    with gzip.open(status.FILE) as f:
        data = f.read(180001)
    check(len(data) <= 180000, "witness limit")
    update, headers, nodes, paths = _rlp(data)
    body = rlp.encode([headers, nodes, paths])
    same(body, EXECUTION)
    same(update, BEACON)
    return body, update


@dataclass(frozen=True)
class Index:
    expected: tuple
    pages: tuple

    @classmethod
    def for_bytes(cls, data, expected):
        same(data, expected)
        return cls(
            expected,
            tuple(
                (len(data[i : i + PAGE]), sha256(data[i : i + PAGE]).hexdigest())
                for i in range(0, len(data), PAGE)
            ),
        )


class Receiver:
    """No SDK or acceptance state. A page hash only records transport progress."""

    def __init__(self, index):
        self.index = index
        self.pages = []

    def accept(self, position, page):
        check(position == len(self.pages) < len(self.index.pages), "page order")
        same(page, self.index.pages[position])
        self.pages.append(page)

    def complete(self):
        check(len(self.pages) == len(self.index.pages), "missing pages")
        data = b"".join(self.pages)
        same(data, self.index.expected)
        return data


def _serve(sock, data, start, stop, rate, wait):
    """Start at an acknowledged page and pace the bytes sent in this request."""
    with sock:
        sock.settimeout(4)
        if wait:
            sleep(wait)
        start_time = perf_counter()
        for offset in range(start, stop, PAGE):
            end = min(stop, offset + PAGE)
            if rate:
                due = start_time + (end - start) / rate
                sleep(max(0, due - perf_counter()))
            sock.sendall(data[offset:end])


def _exact(sock, count):
    page = bytearray()
    while len(page) < count:
        block = sock.recv(count - len(page))
        if not block:
            break
        page.extend(block)
    return bytes(page)


def request(receiver, data, stop, rate, wait):
    """One response from a local source. Partial trailing pages cannot count."""
    start = len(receiver.pages) * PAGE
    check(
        0 <= start < stop <= len(data)
        and 0 <= wait <= 1
        and (rate == 0 or rate >= 8192),
        "invalid request",
    )
    client, server = socket.socketpair()
    client.settimeout(5)
    received = 0
    with ThreadPoolExecutor(max_workers=1) as thread, client:
        sent = thread.submit(_serve, server, data, start, stop, rate, wait)
        for pos in range(len(receiver.pages), len(receiver.index.pages)):
            count = receiver.index.pages[pos][0]
            page = _exact(client, count)
            received += len(page)
            if len(page) != count:
                break
            receiver.accept(pos, page)
        check(client.recv(1) == b"", "unexpected trailing bytes")
        sent.result(timeout=5)
    check(received == stop - start, "unexpected transport length")
    return {"offset": start, "received": received, "saved": len(receiver.pages)}


def transfer(index, data, rate, wait, interrupted=False):
    receiver = Receiver(index)
    log = []
    if interrupted:
        log.append(request(receiver, data, 8 * PAGE + 3072, rate, wait))
        check(len(receiver.pages) == 8, "partial page was retained")
    log.append(request(receiver, data, len(data), rate, wait))
    return receiver.complete(), log
