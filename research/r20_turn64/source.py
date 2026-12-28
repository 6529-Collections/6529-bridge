"""Fixed local Trial 64e. Verify all public inputs without granting authority."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import h, hx
from identity.verify import member
from reader.codec import blob, check, num, parse, u
from research.r20_bindings import verify
from research.r20_bindings.opening import member_v2
from research.r20_list import Activation, parse_list
from research.r20_medium.build import TURN, calendar
from research.r20_medium.source import committee
from research.r20_native import action, signed
from research.r20_native.source import bootstrap, describe, frame
from research.r20_reuse.outbound import state_of
from research.r20_reuse.tables import columns
from tools.r19.shs_archive import entries

FIRST = 20746
LAST = 6096
FIXES = (5736, 6024)
CLOCK = calendar(TURN)
PINS = Path(__file__).with_name("pins.json")


def pins():
    p = parse(PINS.read_bytes())
    for key in ("profile", "closed", "blocks", "bootstrap"):
        signed._pin(p[key])
    return p


def ordered(row):
    raw = row["entries"]
    check(len(raw) == 64, "expected 64 members")
    # The old public-point codec is deliberately limited to 32 entries per call.
    rows = tuple(entries({"entries": raw[:32]}) + entries({"entries": raw[32:]}))
    check(rows[31][3] < rows[32][3], "cross-half order")
    check(
        all(
            active and not first and weight > 0 for _, active, first, *_, weight in rows
        ),
        "seat flags",
    )
    values = u(64, 4) + b"".join(
        kid + key + account + u(weight) + bytes((first, active))
        for account, active, first, kid, key, _, weight in rows
    )
    # One native LT-sum spans both halves, including the original accounts.
    verified = parse_list(row["day"], values)
    check(
        verified.root == blob(row["root"])
        and (verified.w, verified.x, verified.f) == (row["w"], row["x"], row["f"]),
        "native roster",
    )
    return rows, verified


def grouped(raw, slot):
    """Require every prior-slot duty, including the final slot of each old day."""
    body = raw[422 + 25 * num(raw[322:326]) :]
    count = num(body[4:8])
    offset = 8
    votes = []
    for _ in range(count):
        family, n = num(body[offset : offset + 2]), num(body[offset + 2 : offset + 6])
        offset += 6
        for _ in range(n):
            length = num(body[offset : offset + 4])
            offset += 4
            item = body[offset : offset + length]
            offset += length
            if family == 3:
                votes.append(item)
    check(len(votes) == int(slot > 1), "unexpected aggregate count")
    if votes:
        v = votes[0]
        check(
            num(v[:8]) == slot - 1
            and len(v) == 270
            and v[152:174] == u(1, 2) + u(8, 4) + u(1, 2) * 8,
            "wrong native counts",
        )


def audit_plan(snapshot, paths, slot, day, roster):
    selected = state_of(snapshot)
    key = bytes.fromhex("0c29") + u(day, 4)
    k17 = bytes.fromhex("0c17") + u(day, 4)
    plan, tree = paths[slot][hx(key)], paths[slot][hx(k17)]
    value = member_v2(plan, selected.fields, selected.words, key)
    native = k17[:2] + u(1, 2) + member(hx(tree), selected.fields, selected.words, k17)
    ctx = Activation(snapshot[1][11], slot + 24, day, snapshot[1][16], 20, 1)
    check(native[:100] == roster.ce[:100], "different native 0c17")
    current = verify(key, value, roster.entries, ctx, roster_ce=native)
    return {
        "slot": slot,
        "day": day,
        "root": hx(roster.root),
        "pairs": hx(current.pairs_hash),
        "weights": hx(current.weights_hash),
        "plan": hx(keccak(value)),
        "roster": hx(keccak(native)),
        "flags": current.roster.flags,
        "count": roster.count,
        "w": roster.w,
        "x": roster.x,
        "f": roster.f,
    }


@dataclass
class Loaded:
    pin: bytes
    initial: tuple
    rows: dict
    frames: list
    paths: dict
    plans: list
    final: dict


def load(directory):
    p = pins()
    directory = Path(directory).resolve(strict=True)
    hashes = parse(signed._read(directory, "CLOSED.json", p["closed"]))["sha256"]
    check(
        hashes["profile.json"] == p["profile"]
        and hashes["history/blocks.bin"] == p["blocks"],
        "different sealed bytes",
    )
    pending = set(hashes)

    def take(name):
        pending.remove(name)
        return signed._read(directory, name, hashes[name])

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
        profile["name"] == "roster64e"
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
        rows[day], rosters[day] = ordered(row)
    parent = initial[2]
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
        grouped(data, slot)
        frames.append(frame(data, state, txs))
        parent = root
    final = {}
    for e, row in enumerate(finalizations, 2):
        root = hx(describe(frames[8 * e - 1])[1])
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
    check(all(p["changedWeights"] == 64 for p in plans), "incomplete weight change")
    return Loaded(pin, initial, rows, frames, paths, plans, final)


def mask(bits):
    check(len(bits) == 12 and bits[:4] == u(8, 4), "participation framing")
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
            order = sorted(range(64), key=lambda j: (rows[j][0], rows[j][3]))
            off = num(h("ChainRosterSlot.v1", network)[:8])
            rank = total * ((off + (epoch // 4) * 0x9E3779B97F4A7C15) % (1 << 64)) >> 64
        else:
            floor = weight > total // 2
            order = [j for j in range(64) if not floor or eligible >> j & 1]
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
    # Every proof is checked again in the contract before any archive credit.
    from eth_abi import encode

    from tools.r19.native_relay import STATE

    encoded = encode(["bytes32", STATE], [keccak(b"6529.State.v2"), parent[1]])
    words = [encoded[j : j + 32] for j in range(0, len(encoded), 32)]

    def opening(tag, e, i):
        key = bytes((12, tag)) + u(e)
        return member(hx(link[5][i]), parent[0], words, key)

    def support(t, seed):
        groups = committee(network, t, seed)
        return sum(1 << i for g in groups[:7] for i in g)

    seed = opening(17, epoch - 2, 5)
    current = support(epoch, seed)
    prior = support(epoch - 1, opening(17, epoch - 3, 4))
    stake = sum(row[-1] for i, row in enumerate(rows[day]) if current >> i & 1)
    check(
        prior == mask(opening(25, epoch - 1, 3))
        and prior.bit_count() == current.bit_count() == 56,
        "incomplete grouped vote",
    )
    old_ids = set()
    masks = []
    if state[1] >= 3:
        for i in range(4):
            vote_epoch = epoch - 7 + i
            bits = mask(opening(25, vote_epoch, 9 + i))
            check(bits == 2**64 - 1, "unexpected lookback set")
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
