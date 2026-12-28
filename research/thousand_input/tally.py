"""Compare the pinned finality and participation openings with the included duty sets."""

from reader.codec import blob, check, num, u
from research.seats_input.source import point_bytes, weight
from tools.r19.rotation_frames import _member
from tools.r19.shs_links import get_proof, openings

from .codec import mask, participation
from .frame import E, H, N, P, T


def transition(rows, frames, finality, slot, seats=N):
    row = rows[slot]
    after = row["after"]
    expected = (
        u(after["bits"], 1)
        + point_bytes(after["previous_justified"])
        + point_bytes(after["justified"])
        + point_bytes(after["finalized"])
        + u(after["previous_weight"])
        + u(after["current_weight"])
        + u(after["oldest_epoch"])
    )
    check(expected == finality[slot], "different archived finality fields")
    if slot == 288:
        return
    previous = rows[slot - 1]
    assigned = sorted(previous["duties"])
    check(
        row["before"] == previous["after"]
        and mask(assigned, seats).bit_count() == seats // 8,
        "different prior context",
    )
    if slot == T:
        assigned.pop(0)
    epoch = (slot - 1) // 8
    check(
        frames[slot][5] == assigned
        and row["votes"][0]["source"] == row["before"]["justified"]
        and row["votes"][0]["target"]["root"] == rows[epoch * 8]["root"],
        "different duty cohort or signed checkpoint",
    )


def opened_mask(row, frame, epoch, seats=N):
    key = bytes.fromhex("0c19") + u(epoch)
    item = row["consensus"]["participation"][str(epoch)]
    proof = get_proof(item, "0x" + key.hex())
    value = _member(row, frame[0], key, proof)
    bits = participation(value, seats)
    reported = row["masks"][str(epoch)]
    check(
        bits == mask(reported["indices"], seats)
        and value[4:] == blob(reported["bitmap"], seats // 8),
        "wrong native participation opening",
    )
    return bits


def timely(frames, epoch, seats=N):
    # The last duty signs at epoch*8+7 and reaches the next boundary after FFG ticks.
    bits = 0
    for slot in range(epoch * 8 + 1, epoch * 8 + 8):
        group = mask(frames[slot][5], seats)
        check(not bits & group, "duplicate timely participant")
        bits |= group
    boundary = mask(frames[epoch * 8 + 8][5], seats)
    missing = ((1 << seats) - 1) ^ bits
    check(bits.bit_count() == 7 * seats // 8, "different timely population")
    expected = missing & (missing - 1) if epoch == 38 else missing
    check(expected == boundary, "different boundary cohort")
    return bits, boundary


def checkpoints(rows, frames, finality, incoming):
    seats = len(incoming)
    parent = rows[P]
    proofs = openings(parent, E // 8)
    keys = [
        bytes.fromhex("0c1a"),
        *(bytes.fromhex("0c19") + u(epoch) for epoch in (37, 38)),
        *(bytes.fromhex("0c11") + u(epoch) for epoch in (36, 37, 38)),
    ]
    values = [
        _member(parent, frames[P][0], key, proof)
        for key, proof in zip(keys, proofs, strict=True)
    ]
    check(
        values[0] == finality[P] and all(len(v) == 32 and any(v) for v in values[3:]),
        "different parent openings",
    )
    masks = {37: participation(values[1], seats), 38: participation(values[2], seats)}
    prior, previous_boundary = timely(frames, 37, seats)
    check(
        masks[37]
        == (1 << seats) - 1
        == (prior | previous_boundary)
        == opened_mask(parent, frames[P], 37, seats),
        "different complete prior epoch",
    )
    late = {}
    for epoch in (38, 39):
        bits, boundary = timely(frames, epoch, seats)
        if epoch == 39:
            masks[39] = bits
        slot = (epoch + 1) * 8
        check(
            bits == masks[epoch]
            and opened_mask(rows[slot - 1], frames[slot - 1], epoch, seats) == bits
            and opened_mask(rows[slot], frames[slot], epoch, seats) == bits | boundary,
            "different boundary opening",
        )
        late[slot] = weight(incoming, boundary)
        check(
            num(finality[slot][121:129]) == weight(incoming, bits) + late[slot]
            and num(finality[slot][129:137]) == 0,
            "different boundary inclusion weight",
        )
    weights = {epoch: weight(incoming, bits) for epoch, bits in masks.items()}
    # All enrolled entries are active, with no first-day entries. Hence W = X and F = 0.
    total = sum(e[6] for e in incoming)
    check(
        weights[37] == total and all(3 * w > 2 * total for w in weights.values()),
        "insufficient support",
    )
    selected = u(E // 8) + blob(rows[E]["root"])
    check(
        finality[P][41:81] == selected
        and num(finality[P][81:89]) < E // 8
        and finality[T][81:121] == selected
        and finality[H][41:81] == u(T // 8) + blob(rows[T]["root"])
        and (
            num(finality[P][121:129]),
            num(finality[P][129:137]),
            num(finality[H - 1][129:137]),
        )
        == (weights[37], weights[38], weights[39]),
        "different native transition",
    )
    return proofs, masks, weights, late
