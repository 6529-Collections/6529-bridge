"""Ordered public roster projections. An opening alone never authorizes a transition."""

from dataclasses import dataclass
from struct import Struct

from eth_hash.auto import keccak
from pyblst import BlstP1Element

from finality.codec import h
from reader.codec import check, num, u, uint
from tools.r19.native_relay import DAY_MS
from tools.r19.population import MAX_KEYS, roster

ENTRY = Struct(">32s48s32sQBB")
KEY_TAG = bytes.fromhex("0c29")
SCHEMA = KEY_TAG + u(1, 2)
FIELDS = Struct(">32sQI32s32sIHIQQQB32s32s")
VALUE_SIZE = len(SCHEMA) + FIELDS.size
SUITE = 1
CAP_INACTIVE = 1
ROSTER_SIZE = 101


@dataclass(frozen=True)
class Roster:
    day: int
    root: bytes
    count: int
    w: int
    x: int
    f: int
    flags: int
    keys: bytes
    weights: bytes
    entries: bytes
    ce: bytes

    @property
    def keys_hash(self):
        return keccak(self.keys)

    @property
    def weights_hash(self):
        return keccak(self.weights)


def parse_list(day, entries, expected_ce=None):
    """Bind both commitments to the list. Caller authenticates any supplied 0c17 value."""
    uint(day, 32)
    roster_flags = 0
    if expected_ce is not None:
        check(
            type(expected_ce) is bytes and len(expected_ce) == ROSTER_SIZE,
            "wrong 0c17 length",
        )
        roster_flags = expected_ce[-1]
        check(roster_flags in (0, CAP_INACTIVE), "unsupported roster flags")
    check(type(entries) is bytes and len(entries) >= 4, "missing count")
    count = num(entries[:4])
    check(
        0 < count <= MAX_KEYS and len(entries) == 4 + ENTRY.size * count,
        "wrong list size",
    )
    accounts = set()
    packed, keys, weights = bytearray(), bytearray(), bytearray()
    for kid, key, account, weight, first, active in ENTRY.iter_unpack(entries[4:]):
        check(first <= 1 and active <= 1 and first + active <= 1, "invalid flags")
        check(kid == h("KeyId.v1", 4, keccak(key)), "different key ID")
        point = BlstP1Element.uncompress(key)
        check(
            point != BlstP1Element() and point.compress() == key, "invalid public key"
        )
        flags = first | (active << 1)
        suffix = u(weight) + u(flags, 1)
        keys += key
        weights += suffix
        packed += kid + account + suffix
        accounts.add(account)
    # Native LT-sum tree checks strict key order, overflow and positive total.
    native = roster(day, bytes(packed))
    _, _, top, total, active, first = native.header
    ce = (
        bytes.fromhex("0c170001")
        + native.root
        + top
        + u(count, 4)
        + u(len(accounts), 4)
        + u(total)
        + u(active)
        + u(first)
        + u(roster_flags, 1)
    )
    if expected_ce is not None:
        check(expected_ce == ce, "different 0c17 roster opening")
    return Roster(
        day,
        native.root,
        count,
        total,
        active,
        first,
        roster_flags,
        bytes(keys),
        bytes(weights),
        entries,
        ce,
    )


@dataclass(frozen=True)
class Record:
    """schedule_root and rule_version describe the fixing epoch's first slot."""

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
    keys_hash: bytes
    weights_hash: bytes

    @property
    def key(self):
        return KEY_TAG + u(self.day, 4)

    @property
    def value(self):
        return encode(self)


def encode(record):
    """Write one definite big-endian record. Width checks precede struct packing."""

    def word(value):
        check(
            type(value) is bytes and len(value) == 32 and any(value), "bad commitment"
        )
        return value

    check(
        uint(record.suite, 16) == SUITE and uint(record.flags, 8) in (0, CAP_INACTIVE),
        "unsupported suite or roster flags",
    )
    check(uint(record.rule_version, 32) == 20, "wrong rule at fix")
    check(0 < uint(record.count, 32) <= MAX_KEYS, "unsupported count")
    check(
        uint(record.day, 32) > 0 and uint(record.activation_slot) > 0,
        "wrong activation",
    )
    check(
        0 < uint(record.w) and uint(record.x) + uint(record.f) <= record.w,
        "wrong totals",
    )
    return SCHEMA + FIELDS.pack(
        word(record.previous_root),
        record.activation_slot,
        record.day,
        word(record.roster_root),
        word(record.schedule_root),
        record.rule_version,
        record.suite,
        record.count,
        record.w,
        record.x,
        record.f,
        record.flags,
        word(record.keys_hash),
        word(record.weights_hash),
    )


def decode(key, value):
    """Check CE syntax only. Use verify() to check the list and activation inputs."""
    check(
        type(value) is bytes and len(value) == VALUE_SIZE and value.startswith(SCHEMA),
        "wrong CE",
    )
    record = Record(*FIELDS.unpack_from(value, len(SCHEMA)))
    check(
        type(key) is bytes and key == record.key and encode(record) == value,
        "wrong roster key or value",
    )
    return record


@dataclass(frozen=True)
class Activation:
    """Expected midnight and the authenticated schedule and rule at the fix."""

    previous_root: bytes
    activation_slot: int
    day: int
    schedule_root: bytes
    rule_version: int
    suite: int

    @classmethod
    def at_fix(
        cls,
        previous_root,
        *,
        day,
        day_start_slot,
        slot_ms,
        slots_per_epoch,
        fix_ms,
        fix_slot,
        fix_schedule_root,
        fix_rule_version,
        suite,
    ):
        """Derive midnight using the fixing day's clock. Caller authenticates these inputs."""
        check(uint(slot_ms) and uint(slots_per_epoch), "empty clock")
        check(
            uint(fix_ms) < DAY_MS and fix_ms % (slots_per_epoch * slot_ms) == 0,
            "expected the first slot of the fixing epoch",
        )
        check(
            uint(fix_slot) == uint(day_start_slot) + fix_ms // slot_ms,
            "different fixing slot",
        )
        remaining, remainder = divmod(DAY_MS - fix_ms, slot_ms)
        check(remainder == 0, "midnight between slots")
        return cls(
            previous_root,
            uint(fix_slot + remaining),
            uint(uint(day, 32) + 1, 32),
            fix_schedule_root,
            fix_rule_version,
            suite,
        )


def derive(expected, current):
    check(expected.day == current.day, "different activation day")
    check(
        type(current.ce) is bytes
        and len(current.ce) == ROSTER_SIZE
        and current.flags == current.ce[-1],
        "detached roster flags",
    )
    if current.flags:
        check(
            parse_list(current.day, current.entries, current.ce) == current,
            "different flagged roster",
        )
    return Record(
        expected.previous_root,
        expected.activation_slot,
        current.day,
        current.root,
        expected.schedule_root,
        expected.rule_version,
        expected.suite,
        current.count,
        current.w,
        current.x,
        current.f,
        current.flags,
        current.keys_hash,
        current.weights_hash,
    )


def verify(key, value, entries, expected, *, roster_ce=None):
    """Compare externally authenticated records. This does not verify state membership or finality."""
    record = decode(key, value)
    check(
        record.flags == 0 or roster_ce is not None,
        "CAP_INACTIVE requires the 0c17 opening",
    )
    check(
        record.activation_slot == expected.activation_slot
        and record.day == expected.day,
        "different activation slot or day",
    )
    current = parse_list(expected.day, entries, roster_ce)
    check(
        encode(derive(expected, current)) == value,
        "different activation or ordered roster",
    )
    return current
