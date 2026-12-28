"""Destination policy for two specific calls in the isolated replay. No RPC or signing."""

from dataclasses import dataclass

from eth_abi import decode, encode
from eth_abi.exceptions import DecodingError
from eth_hash.auto import keccak

from .codec import ZERO, check, uint, word
from .reader import ADAPTER, verify


TYPES = ("address", "bytes32", "uint256", "uint64", "bytes", "bytes32")
RECIPIENT = bytes.fromhex("42" * 20)
TOKEN = bytes.fromhex("33" * 20)
TOKEN_HASH = bytes.fromhex("e0d1558f66567ef0d945cbd8a23a9ee32ef7f2a86be2cc024268b3c6b6eae337")
TRANSFER = keccak(b'transfer(address,uint256)')[:4]


@dataclass(frozen=True)
class Intent:
    recipient: bytes
    wei: int
    token_units: int
    gas: int
    return_hash: bytes


def _interpret(payload, observed_hash):
    try:
        values = decode(TYPES, payload, strict=True)
    except (DecodingError, OverflowError) as exc:
        raise ValueError("ABI decoding failed") from exc
    check(encode(TYPES, values) == payload, "noncanonical ABI")
    address, code, value, gas, data, expected = values
    destination = bytes.fromhex(address[2:])
    check(gas == 150000 and code == observed_hash, "gas or runtime")
    if destination == RECIPIENT:
        check(code == ZERO and value > 0 and not data and expected == keccak(b''),
              "unexpected ETH call")
        return Intent(RECIPIENT, value, 0, gas, expected)
    check(destination == TOKEN and code == TOKEN_HASH and value == 0
          and len(data) == 68 and data[:4] == TRANSFER and data[4:36] == bytes(12) + RECIPIENT
          and expected == keccak(word(1)), "unexpected token call")
    units = int.from_bytes(data[36:], "big")
    check(units > 0, "zero transfer")
    return Intent(RECIPIENT, 0, units, gas, expected)


class Rehearsal:
    """One in-memory dummy destination. The only accepted input is a complete replay."""

    def __init__(self, witness: bytes):
        self._history = verify(witness)
        self._used = set()
        self._wei, self._units = 10**17, 73
        self._clock = self._history.timestamp

    @property
    def remaining(self):
        return self._wei, self._units

    @property
    def history(self):
        return self._history

    def _next(self, nonce, now, chain, adapter):
        check(chain == 31337 and adapter == ADAPTER, "wrong destination")
        check(1 <= uint(nonce) <= len(self.history.messages), "unknown nonce")
        message = self.history.messages[nonce - 1]
        check(message.id not in self._used, "already spent")
        check(nonce == len(self._used) + 1, "out of order")
        check(self._clock <= uint(now), "time rollback")
        return message

    def expire(self, nonce, now, chain=31337, adapter=ADAPTER):
        message = self._next(nonce, now, chain, adapter)
        check(now > message.deadline, "still live")
        self._used.add(message.id)
        self._clock = now
        return message.leaf

    def deliver(self, nonce, now, observed_hash, result, chain=31337, adapter=ADAPTER):
        message = self._next(nonce, now, chain, adapter)
        check(now <= message.deadline, "invalid destination time")
        intent = _interpret(message.payload, observed_hash)
        check(type(result) is bytes and len(result) <= 4096 and keccak(result) == intent.return_hash,
              "wrong return data")
        check(intent.wei <= self._wei and intent.token_units <= self._units, "insufficient balance")
        self._wei -= intent.wei
        self._units -= intent.token_units
        self._clock = now
        self._used.add(message.id)
        return intent
