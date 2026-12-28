"""Read pinned, contiguous synthetic histories for V29. This grants no authority."""

import json
from hashlib import sha256
from itertools import pairwise
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from finality.codec import h, hx
from identity.verify import member
from reader.codec import blob, check, num, parse, u
from research.r20_list import parse_list
from research.r20_native import action, signed
from research.r20_native.replay import describe, start_pin
from research.r20_reuse.tables import columns
from research.r20_wide_input import source as wide
from tools.r19 import native_relay as wire
from tools.r19.shs_archive import entries

from .frames import checked_frame
from .pins import PROFILE_1024, SEAL_1024

CLOCK = wide.CLOCK
FIRST = wide.FIRST
FIXES = wide.FIXES
POSTS = wide.POSTS
LAST = wide.LAST

# The bootstrap always contains exactly these five public genesis files.
GENESIS = ("identities", "network-id", "release-schedule", "roster", "schedule")


def width(seats):
    check(type(seats) is int and seats in (256, 1024), "unsupported roster size")
    return seats // 8


def pins(seats=1024):
    width(seats)
    if seats == 256:
        return wide.pins(256)
    check(PROFILE_1024 is not None, "1024-seat bootstrap not pinned")
    current = dict(PROFILE_1024)
    current["genesis"] = dict(PROFILE_1024["genesis"])
    check(
        set(current)
        == {"profile", "profileKeccak", "anchorRoot", "bootstrap", "genesis"},
        "unexpected profile pins",
    )
    check(set(current["genesis"]) == set(GENESIS), "unexpected genesis pins")
    if SEAL_1024 is not None:
        check(set(SEAL_1024) == {"closed", "blocks"}, "incomplete seal")
        current.update(SEAL_1024)
    for key, value in current.items():
        if key != "genesis":
            signed._pin(value)
    for name in GENESIS:
        signed._pin(current["genesis"][name])
    return current


def trial_for(seal):
    if wide.pins(256)["closed"] == seal:
        return 256, pins(256)
    if SEAL_1024 is not None and seal == SEAL_1024["closed"]:
        return 1024, pins(1024)
    raise ValueError("unrecognized trial seal")


def large_json(data, seats, per_seat):
    """Only the pinned profile and roster array scale beyond small-fixture JSON."""
    width(seats)
    if seats == 256:
        return parse(data)
    check(len(data) <= seats * per_seat, "oversize native export")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=action._unique)
    except RecursionError as exc:
        raise ValueError("export too deep") from exc


def committee(network, epoch, mix, seats):
    """One committee per duty slot. Both fixtures use the same native shuffle."""
    per_slot = width(seats)
    seed = h("ChainCommittees.v1", network, epoch, mix)
    perm = list(range(seats))
    for m in range(seats - 1):
        i = seats - 1 - m
        if m % 4 == 0:
            word = h("ChainShuffle.v1", seed, m // 4)
        offset = m % 4 * 8
        j = num(word[offset : offset + 8]) % (i + 1)
        perm[i], perm[j] = perm[j], perm[i]
    return [perm[i : i + per_slot] for i in range(0, seats, per_slot)]


def ordered(row, seats):
    raw = row["entries"]
    width(seats)
    check(len(raw) == seats, "different roster count")
    # The public-point codec limits individual batches to 32 entries. Key order
    # and the native weighted tree must still cover the entire original list.
    rows = tuple(
        entry
        for start in range(0, seats, 32)
        for entry in entries({"entries": raw[start : start + 32]})
    )
    check(all(a[3] < b[3] for a, b in pairwise(rows)), "wrong cross-page order")
    check(
        all(
            active and not first and weight > 0 for _, active, first, *_, weight in rows
        ),
        "seat flags",
    )
    values = u(seats, 4) + b"".join(
        kid + key + account + u(weight) + bytes((first, active))
        for account, active, first, kid, key, _, weight in rows
    )
    verified = parse_list(row["day"], values)
    check(
        verified.root == blob(row["root"])
        and (verified.w, verified.x, verified.f) == (row["w"], row["x"], row["f"]),
        "native roster",
    )
    return rows, verified


def account_order(rows):
    """Return native roster indices in stable account order."""
    width(len(rows))
    return tuple(sorted(range(len(rows)), key=lambda i: (rows[i][0], i)))


def bootstrap(profile):
    """Check the full pinned calendar without reopening a generic-size JSON file."""
    fields = wire.state(profile["anchorState"])
    changes = profile["schedule"]
    first, offset = divmod(fields[3], wire.DAY_MS)
    check(
        offset == 0 and fields[0] == blob(profile["network"]),
        "wrong genesis clock or network",
    )
    clock = CLOCK
    check(
        first == FIRST
        and tuple((r["version"], r["activationSlot"]) for r in changes)
        == clock.changes,
        "different scheduled rules",
    )
    prefixes = [bytes(32)] * clock.changes[-1][0]
    for r in changes:
        v, slot = r["version"], r["activationSlot"]
        expected = {
            "activationEpoch": slot // 8,
            "slotMs": clock.slot_ms,
            "slotsPerEpoch": 8,
            "epochMs": clock.slot_ms * 8,
            "slotsPerDay": clock.slots,
            "committeeCap": 200,
            "maxCommitteesPerSlot": 16,
            "voteInclusionEpochs": 2,
            "finalityNum": 2,
            "finalityDen": 3,
            "floorNum": 1,
            "floorDen": 2,
            "proposerWindowEpochs": 4 if v >= 3 else 0,
            "fixSlotOffsetInDay": wire.FIX_MS // clock.slot_ms,
        }
        check(
            all(type(r.get(k)) is int and r[k] == n for k, n in expected.items()),
            "unsupported schedule",
        )
        prefixes[v - 1] = blob(r["activatedRoot"])
    initial = (
        blob(profile["genesisFilesRoot"]),
        blob(profile["activationId"]),
        blob(profile["anchorRoot"]),
        blob("0x" + profile["releaseSha256"].removeprefix("0x")),
        tuple(prefixes),
        blob(profile["anchorHeader"], None),
        fields,
    )
    return clock, start_pin(initial), initial


def _profile(seats, p, take):
    profile_data = take("profile.json")
    check(keccak(profile_data).hex() == p["profileKeccak"], "profile Keccak")
    profile = large_json(profile_data, seats, 8192)
    for name in GENESIS:
        key = "genesis/" + name
        check(sha256(take(key)).hexdigest() == p["genesis"][name], "genesis mismatch")
    clock, pin, initial = bootstrap(profile)
    check(
        clock == CLOCK
        and pin == signed._pin(p["bootstrap"])
        and initial[2].hex() == p["anchorRoot"]
        and initial[3].hex() == p["genesis"]["release-schedule"],
        "different bootstrap",
    )
    check(
        profile["name"] == {256: "roster256f", 1024: "roster1024g"}[seats]
        and len(profile["firstRoster"]["entries"]) == seats
        and profile["omission"] is None
        and profile["fixture"] is True
        and profile["actionIssued"] is False
        and "actionPlan" not in profile
        and profile["trialSchema"] == 2
        and profile["trialFamily"] == "0x0c29"
        and profile["day"] == FIRST
        and profile["slotsPerDay"] == 288
        and (
            profile["activation20"],
            profile["fixSlot"],
            profile["activationSlot"],
            profile["lastSlot"],
        )
        == (5472, 5736, 5760, LAST),
        "wrong profile",
    )
    check(len(profile["syntheticDays"]) == 22, "daily inputs")
    for i, row in enumerate(profile["syntheticDays"]):
        check(
            row["day"] == FIRST + i
            and row["slot"] == 240 + i * 288
            and blob(row["systemItem"], None).startswith(b"\x00\x01" + u(FIRST + i, 4)),
            "daily order",
        )
    if seats == 1024:
        first = profile["firstRoster"]
        check(
            first["w"] == first["x"] == 278_784_000 and first["f"] == 0,
            "different initial weight",
        )
    return profile, initial, pin


def preflight(directory, seats):
    """Check only the independently pinned bootstrap inputs before any history read."""
    p = pins(seats)
    directory = Path(directory).resolve(strict=True)

    def take(name):
        expected = (
            p["profile"]
            if name == "profile.json"
            else p["genesis"][name.removeprefix("genesis/")]
        )
        return signed._read(directory, name, expected)

    profile, initial, pin = _profile(seats, p, take)
    _, roster = ordered(profile["firstRoster"], seats)
    check(initial[-1][11] == roster.root, "wrong anchor roster")
    return profile, initial, pin


def load(directory):
    directory = Path(directory).resolve(strict=True)
    path = (directory / "CLOSED.json").resolve(strict=True)
    check(path.is_relative_to(directory) and path.is_file(), "nonlocal seal")
    manifest = path.read_bytes()
    seats, p = trial_for(sha256(manifest).hexdigest())
    hashes = parse(manifest)["sha256"]
    check(
        hashes["profile.json"] == p["profile"]
        and hashes["history/blocks.bin"] == p["blocks"],
        "different sealed bytes",
    )
    pending = set(hashes)

    def take(name):
        pending.remove(name)
        return signed._read(directory, name, hashes[name])

    profile, initial, pin = _profile(seats, p, take)
    clock = CLOCK
    states = action._state_rows(take("history/states.json"), LAST)
    check(
        len(states) == LAST + 1 and all(r["slot"] == i for i, r in enumerate(states)),
        "wrong extent",
    )
    lists = large_json(take("history/rosters.json"), seats, 22 * 1024)
    check(
        [r["day"] for r in lists] == list(range(FIRST, FIRST + 22)),
        "wrong roster order",
    )
    finalizations = parse(take("history/finalizations.json"))
    if "history/transactions.json" in pending:
        check(parse(take("history/transactions.json")) == [], "unexpected transactions")
    blocks = action._raw_blocks(
        take("history/blocks.bin"),
        states,
        clock,
        initial,
        lists,
        profile,
        {},
        take,
        hashes,
    )
    paths = {}
    for row in states:
        slot = row["slot"]
        name = f"history/open-{slot}.json"
        if name in pending:
            paths[slot] = signed._openings(take(name), row)
    check(not pending, "unconsumed public archive member")
    rows, rosters = {}, {}
    for row in lists:
        day = row["day"]
        rows[day], rosters[day] = ordered(row, seats)
    parent = initial[2]
    checkpoints = {0: parent}
    frames = []
    for slot, (data, state, txs) in enumerate(blocks, 1):
        rule = min(slot // 288 + 1, 20)
        real, root, _, prior = describe((data, state))
        check(
            real == slot
            and parent == prior
            and state[0] == initial[-1][0]
            and state[1] == rule
            and state[2] == slot
            and state[3] == initial[-1][3] + slot * clock.slot_ms
            and state[-1] == initial[4][rule - 1],
            "signed branch",
        )
        frame, vote = checked_frame(data, state, txs, slot, width(seats))
        if vote is not None:
            duty_day = FIRST + (slot - 1) // 288
            wide.check_vote(vote, slot, parent, checkpoints, rosters[duty_day].root)
        if slot % 8 == 0:
            checkpoints[slot // 8] = root
        frames.append(frame)
        parent = root
    final = {}
    for e, row in enumerate(finalizations, 2):
        root = hx(checkpoints[e])
        check(
            row["epoch"] == e and row["at"] == 8 * e + 16 and row["root"] == root,
            "different native finalization",
        )
        final[e] = (row["at"], row["root"])
    check(len(final) == 759 and final[760][0] == LAST, "incomplete native records")
    plans = []
    for slot in FIXES:
        day = FIRST + slot // 288 + 1
        plans.append(wide.audit_plan(frames[slot - 1], paths, slot, day, rosters[day]))
        previous = columns(rows[day - 1])[0]
        current = columns(rows[day])[0]
        check(
            previous[0] == current[0] and previous[1] != current[1],
            "unexpected pair or weight transition",
        )
        plans[-1]["changedWeights"] = sum(
            a[-1] != b[-1] for a, b in zip(rows[day - 1], rows[day], strict=True)
        )
    check(all(p["changedWeights"] == seats for p in plans), "incomplete weight change")
    return wide.Loaded(pin, initial, rows, frames, paths, plans, final)


def mask(bits, seats):
    n = width(seats)
    check(len(bits) == n + 4 and bits[:4] == u(n, 4), "participation framing")
    return int.from_bytes(bits[4:], "little")


def eligibility(link, rows):
    """Compare first-credit masks and the complete four-epoch proposer window."""
    state = link[0][1]
    epoch = state[4] + 2
    day = FIRST + state[2] // 288
    network = state[0]
    parent = link[1]
    seats = len(rows[day])
    group_size = width(seats)
    encoded = encode(["bytes32", wire.STATE], [keccak(b"6529.State.v2"), parent[1]])
    words = [encoded[j : j + 32] for j in range(0, len(encoded), 32)]

    def opening(tag, e, i):
        key = bytes((12, tag)) + u(e)
        return member(hx(link[5][i]), parent[0], words, key)

    def support(t, seed):
        groups = committee(network, t, seed, seats)
        return sum(1 << i for g in groups[:7] for i in g)

    seed = opening(17, epoch - 2, 5)
    current = support(epoch, seed)
    prior = support(epoch - 1, opening(17, epoch - 3, 4))
    stake = sum(row[-1] for i, row in enumerate(rows[day]) if current >> i & 1)
    check(
        prior == mask(opening(25, epoch - 1, 3), seats)
        and prior.bit_count() == current.bit_count() == 7 * group_size,
        "incomplete grouped vote",
    )
    old_ids = set()
    masks = []
    if state[1] >= 3:
        for i in range(4):
            vote_epoch = epoch - 7 + i
            bits = mask(opening(25, vote_epoch, 9 + i), seats)
            check(bits == (1 << seats) - 1, "unexpected lookback set")
            voters = rows[FIRST + vote_epoch // 36]
            masks.append(bits)
            old_ids.update(row[3] for j, row in enumerate(voters) if bits >> j & 1)
    eligible = sum(1 << i for i, row in enumerate(rows[day]) if row[3] in old_ids)
    power, chosen, special = wide.draws(
        epoch, state[1], seed, network, rows[day], eligible, link[-1]
    )
    order = account_order(rows[day])
    for _, position, chosen_index in special:
        check(order[position] == chosen_index, "wrong stable account permutation")
    return {
        "prior": hex(prior),
        "current": hex(current),
        "stake": stake,
        "lookback": [hex(m) for m in masks],
        "eligible": hex(eligible),
        "weight": power,
        "primary": chosen,
        "accountOrder": special,
    }
