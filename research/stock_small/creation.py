"""Materialize the exact sealed 10,307-byte runtime from inert public fragments."""

import rlp
from eth_hash.auto import keccak

from reader.codec import check
from research.stock_recovery.meter import HELPER

CUT = 5152
LENGTH = 10307
SENDER = 3


def address(account, nonce):
    return keccak(rlp.encode([account, nonce]))[-20:]


def push2(n):
    return b"\x61" + n.to_bytes(2, "big")


def fragment(chunk):
    # STOP prefix leaves the fragment inert on calls. Init copies from its own data.
    content = b"\0" + chunk
    body = push2(len(content)) + bytes.fromhex("80600a5f395ff3")
    check(len(body) == 10, "init offset")
    return body + content


def assemble(first, second):
    # Copy bytes [1:] from each fragment. No external calls or mutable inputs.
    init = b""
    for account, start, length in [(first, 0, CUT), (second, CUT, LENGTH - CUT)]:
        check(len(account) == 20, "address width")
        init += push2(length) + b"\x60\x01" + push2(start) + b"\x73" + account + b"\x3c"
    # Hash [0:LENGTH] and return exactly that memory only when equal.
    init += push2(LENGTH) + bytes.fromhex("5f207f") + HELPER + b"\x14"
    init += (
        push2(len(init) + 7)
        + bytes.fromhex("575f5ffd5b")
        + push2(LENGTH)
        + bytes.fromhex("5ff3")
    )
    return init
