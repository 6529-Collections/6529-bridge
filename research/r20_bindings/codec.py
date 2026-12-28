"""Opt-in 0c29/0002 encoding experiment, with no deployment or authority surface."""

from dataclasses import dataclass
from hashlib import sha256

from eth_hash.auto import keccak

from reader.codec import check, num, u, uint
from research.r20_list import Roster, parse_list
from research.r20_list.codec import ENTRY, MAX_KEYS

KEY_TAG = bytes.fromhex("0c29")
V1 = KEY_TAG + b"\x00\x01"
V2 = KEY_TAG + b"\x00\x02"
DAY1_V1 = "02a8fafd6dcc7713398214229d7f9de31c7b1f07626dc2ff36a3142d5ae25c40"


@dataclass(frozen=True)
class Columns:
    roster: Roster
    pairs: bytes

    @property
    def pairs_hash(self):
        return keccak(self.pairs)

    @property
    def keys_hash(self):
        return self.roster.keys_hash

    @property
    def weights_hash(self):
        return self.roster.weights_hash


def columns(roster):
    """Bind all preimages to the canonical list and the supplied native 0c17 value."""
    checked = parse_list(roster.day, roster.entries, roster.ce)
    check(checked == roster, "detached roster fields")
    rows = ENTRY.iter_unpack(checked.entries[4:])
    return Columns(
        checked, b"".join(key + account for _, key, account, _, _, _ in rows)
    )


@dataclass(frozen=True)
class Record:
    previous_root: bytes
    activation_slot: int
    day: int
    roster_root: bytes
    schedule_root: bytes
    rule_version: int
    suite: int
    count: int
    w: int
    x: int
    f: int
    flags: int
    pairs_hash: bytes
    weights_hash: bytes

    @property
    def key(self):
        return KEY_TAG + u(self.day, 4)


def encode(record):
    """Encode only the candidate schema. No fallback to the keys-only format."""
    check(uint(record.rule_version, 32) in (1, 20), "unsupported synthetic rule")
    check(
        uint(record.suite, 16) == 1 and uint(record.flags, 8) in (0, 1),
        "unsupported suite or flags",
    )
    check(0 < uint(record.count, 32) <= MAX_KEYS, "invalid count")
    check(uint(record.day, 32) > 0 and uint(record.activation_slot) > 0, "invalid time")
    check(
        0 < uint(record.w) and uint(record.x) + uint(record.f) <= record.w,
        "invalid totals",
    )

    def digest(value):
        check(
            type(value) is bytes and len(value) == 32 and any(value),
            "invalid commitment",
        )
        return value

    return b"".join(
        (
            V2,
            digest(record.previous_root),
            u(record.activation_slot),
            u(record.day, 4),
            digest(record.roster_root),
            digest(record.schedule_root),
            u(record.rule_version, 4),
            u(record.suite, 2),
            u(record.count, 4),
            u(record.w),
            u(record.x),
            u(record.f),
            u(record.flags, 1),
            digest(record.pairs_hash),
            digest(record.weights_hash),
        )
    )


def decode(key, value):
    """Check the 211-byte schema and day key. This does not verify native authorization."""
    check(
        type(value) is bytes and len(value) == 211 and value[:4] == V2, "wrong schema"
    )
    record = Record(
        value[4:36],
        num(value[36:44]),
        num(value[44:48]),
        value[48:80],
        value[80:112],
        num(value[112:116]),
        num(value[116:118]),
        num(value[118:122]),
        num(value[122:130]),
        num(value[130:138]),
        num(value[138:146]),
        value[146],
        value[147:179],
        value[179:],
    )
    check(
        type(key) is bytes and key == record.key and encode(record) == value,
        "different key or bytes",
    )
    return record


def derive(expected, current):
    r = current.roster
    check(expected.day == r.day, "different activation day")
    return Record(
        expected.previous_root,
        expected.activation_slot,
        r.day,
        r.root,
        expected.schedule_root,
        expected.rule_version,
        expected.suite,
        r.count,
        r.w,
        r.x,
        r.f,
        r.flags,
        current.pairs_hash,
        current.weights_hash,
    )


def verify(key, value, entries, expected, *, roster_ce=None):
    """Caller authenticates the fixing context, registration and any supplied roster CE."""
    record = decode(key, value)
    check(record.flags == 0 or roster_ce is not None, "missing 0c17")
    current = columns(parse_list(expected.day, entries, roster_ce))
    check(encode(derive(expected, current)) == value, "different binding or context")
    return current


@dataclass(frozen=True)
class Comparison:
    previous: Columns
    current: Columns
    v1: bytes
    v2: bytes


def compare(transition):
    """Recompute both projections without changing the archived version-one record."""
    previous, current = columns(transition.previous), columns(transition.current)
    check(transition.current.day == transition.previous.day + 1, "non-adjacent days")
    value = encode(derive(transition.expected, current))
    expected = V1 + value[4:147] + current.keys_hash + value[179:]
    if transition.rule_version == 1:
        check(
            sha256(expected).hexdigest() == DAY1_V1,
            "different signed day-one projection",
        )
    else:
        check(expected == transition.value, "different keys-only encoding")
    return Comparison(previous, current, expected, value)
