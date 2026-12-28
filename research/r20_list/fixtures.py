"""Finite illustrative projections under a synthetic application label."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import blob, check, parse, u
from tools.r19.native_relay import DEFAULT_SLOT_MS, FIRST_DAY, FIX_MS, slots_per_day

from .codec import ENTRY, SUITE, Activation, Roster, derive, parse_list

HERE = Path(__file__).resolve().parent
ARCHIVES = parse((HERE / "archives.json").read_bytes())
HISTORY = "c597dd22124cef4c0eb11a6899879faa92050f509b1224cfae7144587e7abe52"


@dataclass(frozen=True)
class Transition:
    """Hypothetical projection with a label for the rule prefix at the first fixing slot."""

    network: bytes
    previous: Roster
    current: Roster
    activation_slot: int
    schedule_root: bytes
    rule_version: int = 20
    suite: int = SUITE

    @property
    def expected(self):
        return Activation(
            self.previous.root,
            self.activation_slot,
            self.current.day,
            self.schedule_root,
            self.rule_version,
            self.suite,
        )

    @property
    def record(self):
        return derive(self.expected, self.current)

    @property
    def key(self):
        return self.record.key

    @property
    def value(self):
        return self.record.value


def _illustration(network, previous, current):
    check(
        (previous.day, current.day) == (FIRST_DAY, FIRST_DAY + 1),
        "wrong illustrative days",
    )
    # The illustrative label stands in for the authenticated prefix at the fix.
    label = keccak(
        b"6529.R20.DerivedListOnly.v1" + network + previous.root + current.root
    )
    context = Activation.at_fix(
        previous.root,
        day=previous.day,
        day_start_slot=0,
        slot_ms=DEFAULT_SLOT_MS,
        slots_per_epoch=8,
        fix_ms=FIX_MS,
        fix_slot=264,
        fix_schedule_root=label,
        fix_rule_version=20,
        suite=SUITE,
    )
    check(context.day == current.day, "different illustrative day")
    return Transition(network, previous, current, context.activation_slot, label)


def _fixed(path, expected):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == expected, "different frozen " + path.name)
    return raw


def projection(archive, size):
    """Check five pinned files in a closed synthetic 05, 06 or 07 archive."""
    check(type(size) is int and str(size) in ARCHIVES, "unknown projection")
    pins = ARCHIVES[str(size)]

    def fixed(name):
        return _fixed(Path(archive) / name, pins[name])

    profile = parse(fixed("profile.json"))
    clock = profile["schedule"][0]
    check(
        profile["fixture"] is True
        and profile["activeSeats"] == size
        and clock["day"] == profile["day"] == FIRST_DAY
        and clock["activationSlot"] == 0
        and clock["slotMs"] == DEFAULT_SLOT_MS
        and clock["slotsPerEpoch"] == 8
        and clock["rosterFixMs"] == FIX_MS
        and clock["fixSlotOffsetInDay"] == profile["fixSlot"] == 264
        and clock["fixEpochOffsetInDay"] == 33
        and profile["activationSlot"] == slots_per_day(),
        "wrong synthetic profile",
    )
    lists = []
    for day in (FIRST_DAY, FIRST_DAY + 1):
        r = parse_list(day, fixed(f"entries-{day}.bin"), fixed(f"roster-{day}.ce"))
        check(r.count == size, "different roster size")
        lists.append(r)
    check(
        lists[0].root == blob(profile["firstRoster"]["root"]), "different initial root"
    )
    return _illustration(blob(profile["network"]), *lists)


def example():
    """One departure, two first-day additions and one inactive survivor."""
    path = HERE.parents[1] / "fixtures" / "r19" / "finality" / "history.json"
    entries = parse(_fixed(path, HISTORY))["rosters"][0]["entries"]

    def roster(day, rows):
        data = bytearray(u(len(rows), 4))
        for index, weight, first, active in rows:
            e = entries[index]
            data += ENTRY.pack(
                blob(e["keyId"]),
                blob(e["pubkey"], 48),
                blob(e["account"]),
                weight,
                first,
                active,
            )
        return parse_list(day, bytes(data))

    old = roster(
        FIRST_DAY, [(0, 11, 0, 1), (1, 22, 0, 1), (3, 33, 0, 1), (4, 44, 0, 1)]
    )
    new = roster(
        FIRST_DAY + 1,
        [(0, 19, 0, 1), (2, 3, 1, 0), (3, 5, 0, 0), (4, 51, 0, 1), (5, 2, 1, 0)],
    )
    return _illustration(keccak(b"6529.R20.DerivedListExample.v1"), old, new)
