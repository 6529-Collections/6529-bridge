"""Supplemental post-quantum daily certificates on a pinned local network.

Input days and eligible weights must come from the caller's independent
full Validator checks. The initial key bindings are separate trusted inputs.
This lab has two terms with the same six native identities. It does not
change the native rule, register keys, verify grants or establish finality.
"""

from dataclasses import dataclass

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from .daily_sync import DAY

TERM = 8
SEATS = 6
SIG = 2264
ZERO = bytes(32)
ENROLL = keccak(b"6529.Lab.DailyEnrollment.v1")
ROSTER = keccak(b"6529.Lab.DailyRoster.v1")
DUTY = keccak(b"6529.Lab.DailyAttestation.v1")
OBJECT = keccak(b"6529.Lab.DailyObject.v1")
RECORD = keccak(b"6529.Lab.DailyRecord.v1")


def fixed(value, length):
    return type(value) is bytes and len(value) == length and any(value)


def u64(value):
    check(type(value) is int and 0 <= value < 2**64, "expected uint64")
    return value.to_bytes(8, "big")


def enrollment(network, first, ids, keys):
    check(fixed(network, 32) and type(first) is int and first > 0, "invalid network or day")
    check(type(ids) is tuple and len(ids) == SEATS and all(fixed(i, 32) for i in ids)
          and tuple(sorted(set(ids))) == ids, "expected distinct ordered identities")
    check(type(keys) is tuple and len(keys) == SEATS and all(fixed(k, 40) for k in keys)
          and len(set(keys)) == SEATS, "expected distinct public keys")
    return keccak(ENROLL + network + u64(first) + u64(TERM)
                  + b"".join(i + keccak(k) for i, k in zip(ids, keys, strict=True)))


@dataclass(frozen=True)
class Cursor:
    network: bytes
    ids: tuple
    first: int
    day: int
    parent: bytes
    previous: bytes
    term: bytes
    retired_keys: tuple = ()


def start(network, ids, first, parent, expected):
    check(fixed(parent, 32) and fixed(expected, 32) and fixed(network, 32), "missing external anchor")
    check(type(first) is int and 0 < first <= 2**32 - 2 * TERM, "bad initial day")
    check(type(ids) is tuple and len(ids) == SEATS and all(fixed(i, 32) for i in ids)
          and tuple(sorted(set(ids))) == ids, "expected distinct ordered identities")
    return Cursor(network, ids, first, first, parent, ZERO, expected)


def message(cursor, native, keys, following):
    """Bind the signed statement to the native day and its full voting basis.

    The next key set is committed only on the last duty of term one.
    The previous checkpoint digest excludes the choice of sufficient subset.
    """
    network, ids, day = native
    offset = cursor.day - cursor.first
    check(0 <= offset < 2 * TERM, "retired history")
    check(network == cursor.network and ids == cursor.ids, "unexpected native roster")
    check(type(day) is tuple and len(day) == 11 and day[0] == cursor.day and day[3] == cursor.parent,
          "disconnected day")
    check(all(fixed(x, 32) for x in day[1:6]) and day[6] == day[0] * 86400
          and all(type(v) is int and 0 < v < 2**64 for v in (day[0], *day[6:10])), "bad daily fields")
    weights = day[10]
    check(type(weights) is tuple and len(weights) == SEATS
          and all(type(v) is int and 0 < v < 2**64 for v in weights)
          and sum(weights) == day[9], "wrong eligible weights")
    leaf = offset % TERM
    check(enrollment(network, cursor.day - leaf, ids, keys) == cursor.term, "different enrollment")
    check(not set(keys).intersection(cursor.retired_keys), "retired key")
    check(fixed(following, 32) if offset == TERM - 1 else following == ZERO and type(following) is bytes,
          "unexpected rotation")
    roster = keccak(ROSTER + cursor.term + day[2] + b"".join(map(u64, weights)))
    digest = keccak(DUTY + network + u64(cursor.day) + u64(leaf) + cursor.previous
                    + roster + following + keccak(encode([DAY], [day])))
    return u64(cursor.day) + digest, roster


@dataclass(frozen=True)
class Receipt:
    day: int
    checkpoint: bytes
    roster: bytes
    statement: bytes
    signed: int
    eligible: int
    voters: int
    length: int
    object_hash: bytes

    def encode(self):
        return (RECORD + u64(self.day) + self.checkpoint + self.roster + self.statement
                + u64(self.signed) + u64(self.eligible) + bytes([self.voters])
                + u64(self.length) + self.object_hash)


def accept(xmss, cursor, native, keys, following, bitmap, shares):
    """Check every supplied share. A rejected packet leaves the cursor unchanged."""
    payload, roster = message(cursor, native, keys, following)
    day = native[2]
    leaf = (cursor.day - cursor.first) % TERM
    check(type(bitmap) is int and 0 < bitmap < 1 << SEATS, "wrong voter bitmap")
    check(type(shares) is bytes and len(shares) == bitmap.bit_count() * SIG, "incomplete side data")
    selected = [i for i in range(SEATS) if bitmap & (1 << i)]
    signed = sum(day[10][i] for i in selected)
    check(3 * signed > 2 * day[9], "insufficient eligible weight")
    for j, seat in enumerate(selected):
        share = shares[j * SIG:(j + 1) * SIG]
        check(share[:4] == leaf.to_bytes(4, "big") and xmss.verify(keys[seat], payload, share),
              "wrong scheduled signature")
    body = OBJECT + payload + following + bytes([bitmap]) + shares
    statement = payload[8:]
    receipt = Receipt(day[0], day[1], roster, statement, signed, day[9], bitmap,
                      len(body), keccak(body))
    next_term = following if leaf == TERM - 1 else cursor.term
    retired = cursor.retired_keys + keys if leaf == TERM - 1 else cursor.retired_keys
    after = Cursor(cursor.network, cursor.ids, cursor.first, cursor.day + 1,
                   day[1], statement, next_term, retired)
    return after, receipt, body
