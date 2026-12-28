"""Prepare public CE for the relay. The EVM rechecks every supplied hint."""

from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import h, root
from reader.codec import blob, check, num, parse, u, uint
from tools.r19 import native_relay as wire
from tools.r19.shs_archive import _affine, entries

from .build import Clock
from .replay import describe, start_pin


def bootstrap(path, expected_sha256, days):
    data = Path(path).read_bytes()
    check(sha256(data).hexdigest() == expected_sha256, "different genesis profile")
    profile = parse(data)
    fields = wire.state(profile["anchorState"])
    changes = profile["schedule"]
    first, offset = divmod(fields[3], wire.DAY_MS)
    check(
        offset == 0 and fields[0] == blob(profile["network"]),
        "wrong genesis clock or network",
    )
    clock = Clock(
        first,
        changes[0]["slotMs"],
        tuple((r["version"], r["activationSlot"]) for r in changes),
        days,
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


def _body(body, header, slot, state, txs):
    check(
        body[:4] == bytes.fromhex("41020001") and 0 < num(body[4:8]) <= 6,
        "wrong body schema",
    )
    pos, last = 8, 0
    sections, votes = [], []
    for i in range(num(body[4:8])):
        check(pos + 6 <= len(body), "short section")
        section, count = num(body[pos : pos + 2]), num(body[pos + 2 : pos + 6])
        pos += 6
        check(
            last < section <= 6
            and (i or (section, count) == (1, 1))
            and 0 < count <= (len(body) - pos) // 4,
            "wrong section order or count",
        )
        if section == 6:
            check(count == len(txs), "missing transaction metadata")
        leaves = []
        for j in range(count):
            size = num(body[pos : pos + 4])
            pos += 4
            check(0 < size <= len(body) - pos, "invalid CE item")
            item = body[pos : pos + size]
            pos += size
            if section == 6:
                txid, sigs = txs[j]
                check(
                    len(txid) == 32 and sigs and item.endswith(sigs),
                    "wrong signature CE",
                )
                leaves.append(h("TxLeaf.v1", txid, keccak(sigs)))
                continue
            if section == 1:
                expected = (
                    u(slot)
                    + u(state[3])
                    + u(state[4])
                    + u(state[3] // wire.DAY_MS, 4)
                    + u(state[1], 4)
                    + header[56:120]
                )
                check(size == 128 and item[:96] == expected, "different block context")
            elif section == 3:
                n = num(item[154:158])
                check(
                    0 < n <= 32 and size == 254 + 2 * n and num(item[152:154]) == 1,
                    "wrong vote shape",
                )
                votes.append(_affine(item[-96:]))
            leaves.append(h("BodyItem.v1", section, keccak(item)))
        sections.append(
            h("BodySectionLeaf.v1", section, root("BodySection.v1", leaves))
        )
        last = section
    check(
        pos == len(body)
        and (last == 6 or not txs)
        and root("BodyRoot.v1", sections) == header[248:280],
        "different body commitment",
    )
    return tuple(votes)


def frame(data, state, txs=()):
    slot, _, _, _ = describe((data, state))
    end = 422 + 25 * num(data[322:326])
    header = data[4:end]
    check(
        header[4:36] == state[0]
        and num(header[36:40]) == state[1]
        and num(header[48:56]) == state[2]
        and slot // 8 == state[4],
        "wrong header fields",
    )
    votes = _body(data[end:], header, slot, state, txs)
    return (
        data,
        state,
        _affine(header[120:216]),
        _affine(header[-96:]),
        votes,
        tuple(txs),
    )


def package(clock, initial, rosters, signed):
    """Return the lists and frames for install. signed yields (CE, StateFields, transaction metadata)."""
    days = {}
    for row in rosters:
        day = uint(row["day"], 32)
        check(day not in days, "duplicate roster")
        days[day] = entries(row)
    previous, parent = 0, initial[2]
    result = []
    for height, (data, state, txs) in enumerate(signed, 1):
        slot, block, _, ancestor = describe((data, state))
        rule = next(v for v, start in reversed(clock.changes) if slot >= start)
        day = clock.first_day + slot // clock.slots
        check(
            previous < slot < clock.days * clock.slots
            and ancestor == parent
            and state[2] == height
            and state[0] == initial[-1][0]
            and state[1] == rule
            and state[-1] == initial[4][rule - 1]
            and state[3] == initial[-1][3] + clock.slot_ms * slot
            and day in days,
            "different schedule or branch",
        )
        result.append(frame(data, state, txs))
        previous, parent = slot, block
    check(result, "no signed frames")
    return days, result
