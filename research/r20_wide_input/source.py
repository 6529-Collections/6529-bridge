"""Check sealed synthetic Rule 20 inputs without granting authority."""

from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from finality.codec import h, hx
from identity.verify import member
from reader.codec import blob, check, num, parse, u
from research.r20_list import parse_list
from research.r20_medium.build import TURN, calendar
from research.r20_native import action, signed
from research.r20_native.source import bootstrap, describe, frame
from research.r20_reuse.tables import columns
from research.r20_turn64.source import Loaded, audit_plan, pins as pins64
from tools.r19.native_relay import STATE
from tools.r19.shs_archive import entries

FIRST = 20746
LAST = 6096
FIXES = (5736, 6024)
POSTS = ((5768, 6056), (5776, 6064))
CLOCK = calendar(TURN)
PINS = Path(__file__).with_name("pins.json")


def width(seats):
    check(type(seats) is int and seats in (64, 256), "unsupported roster size")
    return seats // 8


def pins(seats=256):
    width(seats)
    if seats == 64:
        return pins64()
    current = parse(PINS.read_bytes())
    for key in ("profile", "profileKeccak", "bootstrap", "anchorRoot", "closed", "blocks"):
        signed._pin(current[key])
    return current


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
    check(all(a[3] < b[3] for a, b in zip(rows, rows[1:])), "wrong cross-page order")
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


def grouped(raw, slot, seats):
    """Require one full aggregate for the preceding slot, including at midnight."""
    count = width(seats)
    body = raw[422 + 25 * num(raw[322:326]) :]
    sections = num(body[4:8])
    check(body[:4] == bytes.fromhex("41020001") and 1 <= sections <= 6, "wrong body")
    offset, last = 8, 0
    votes = []
    for _ in range(sections):
        check(offset + 6 <= len(body), "short section")
        family = num(body[offset : offset + 2])
        size = num(body[offset + 2 : offset + 6])
        offset += 6
        check(last < family <= 6 and 0 < size <= (len(body) - offset) // 4, "section")
        last = family
        for _ in range(size):
            length = num(body[offset : offset + 4])
            offset += 4
            check(0 < length <= len(body) - offset, "truncated body item")
            if family == 3:
                votes.append(body[offset : offset + length])
            offset += length
    check(
        offset == len(body) and len(votes) == int(slot > 1),
        "unexpected aggregate count",
    )
    if not votes:
        return None
    v = votes[0]
    check(
        num(v[:8]) == slot - 1
        and len(v) == 254 + 2 * count
        and v[152:-96] == u(1, 2) + u(count, 4) + u(1, 2) * count,
        "wrong native counts",
    )
    return v




def check_vote(vote, slot, parent, checkpoints, duty_root):
    """Both dense trials have immediate target/source pairs after startup."""
    target = (slot - 1) // 8
    source = target - 1 if target >= 3 else 0
    check(
        vote[8:40] == parent
        and vote[40:80] == u(source) + (checkpoints[source] if source else bytes(32))
        and vote[80:120] == u(target) + checkpoints[target]
        and vote[120:152] == duty_root,
        "wrong duty head, source, target or roster",
    )


def _profile(directory, seats, p, take):
    profile_data = take("profile.json")
    check(keccak(profile_data).hex() == p["profileKeccak"], "profile Keccak")
    profile = parse(profile_data)
    for name in ("identities", "network-id", "release-schedule", "roster", "schedule"):
        key = "genesis/" + name
        check(sha256(take(key)).hexdigest() == p["genesis"][name], "genesis mismatch")
    clock, pin, initial = bootstrap(directory / "profile.json", p["profile"], 22)
    check(
        clock == CLOCK
        and pin == signed._pin(p["bootstrap"])
        and initial[2].hex() == p["anchorRoot"]
        and initial[3].hex() == p["genesis"]["release-schedule"],
        "different bootstrap",
    )
    check(
        profile["name"] == {64: "roster64e", 256: "roster256f"}[seats]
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
    return profile, initial, pin


def preflight(directory, seats):
    """Check only the independently pinned bootstrap inputs before any history read."""
    directory = Path(directory).resolve(strict=True)
    p = pins(seats)

    def take(name):
        expected = (
            p["profile"]
            if name == "profile.json"
            else p["genesis"][name.removeprefix("genesis/")]
        )
        return signed._read(directory, name, expected)

    profile, initial, pin = _profile(directory, seats, p, take)
    _, roster = ordered(profile["firstRoster"], seats)
    check(initial[-1][11] == roster.root, "wrong anchor roster")
    return profile, initial, pin


def trial_for(seal):
    for seats in (64, 256):
        p = pins(seats)
        if p["closed"] == seal:
            return seats, p
    raise ValueError("unrecognized trial seal")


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

    profile, initial, pin = _profile(directory, seats, p, take)
    clock = CLOCK
    states = action._state_rows(take("history/states.json"), LAST)
    check(
        len(states) == LAST + 1 and all(r["slot"] == i for i, r in enumerate(states)),
        "wrong extent",
    )
    lists = parse(take("history/rosters.json"))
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
        vote = grouped(data, slot, seats)
        if vote is not None:
            duty_day = FIRST + (slot - 1) // 288
            check_vote(vote, slot, parent, checkpoints, rosters[duty_day].root)
        if slot % 8 == 0:
            checkpoints[slot // 8] = root
        frames.append(frame(data, state, txs))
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
        plans.append(audit_plan(frames[slot - 1], paths, slot, day, rosters[day]))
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
    return Loaded(pin, initial, rows, frames, paths, plans, final)


def mask(bits, seats):
    n = width(seats)
    check(len(bits) == n + 4 and bits[:4] == u(n, 4), "participation framing")
    return int.from_bytes(bits[4:], "little")


def draws(epoch, version, seed, network, rows, eligible, frames):
    """Compare signed proposer IDs, without supplying a permutation to the EVM."""
    total = sum(r[-1] for r in rows)
    weight = sum(r[-1] for j, r in enumerate(rows) if eligible >> j & 1)
    chosen = []
    special = []
    for i, item in enumerate(frames):
        slot = epoch * 8 + i
        roster_draw = (
            version >= 3 and epoch % 4 == 0 and i == (0 if version == 3 else 1)
        )
        if roster_draw:
            order = sorted(range(len(rows)), key=lambda j: (rows[j][0], rows[j][3]))
            off = num(h("ChainRosterSlot.v1", network)[:8])
            rank = total * ((off + (epoch // 4) * 0x9E3779B97F4A7C15) % (1 << 64)) >> 64
        else:
            floor = weight > total // 2
            order = [j for j in range(len(rows)) if not floor or eligible >> j & 1]
            rank = num(h("ChainProposer.v1", network, slot, seed)) % (
                weight if floor else total
            )
        for j in order:
            if rank < rows[j][-1]:
                check(item[0][92:124] == rows[j][3], "unexpected proposer or backup")
                chosen.append(j)
                if roster_draw:
                    special.append([slot, order.index(j), j])
                break
            rank -= rows[j][-1]
    check(len(chosen) == 8, "incomplete draws")
    return weight, chosen, special


def eligibility(link, rows):
    """Compare first-credit masks and the complete four-epoch proposer window."""
    state = link[0][1]
    epoch = state[4] + 2
    day = FIRST + state[2] // 288
    network = state[0]
    parent = link[1]
    seats = len(rows[day])
    group_size = width(seats)
    encoded = encode(["bytes32", STATE], [keccak(b"6529.State.v2"), parent[1]])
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
    power, chosen, special = draws(
        epoch, state[1], seed, network, rows[day], eligible, link[-1]
    )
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
