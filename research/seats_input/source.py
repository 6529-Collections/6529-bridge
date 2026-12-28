"""Prepare a single bounded link using the pinned BLS prefix and native SHS frames."""

from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode

from reader.codec import array, blob, check, num, parse, u
from research.seats_prefix import package as prefix
from research.seats_prefix.source import HEAD, fixed
from tools.r19 import shs_frames, shs_paths
from tools.r19.rotation_frames import _member, _nic
from tools.r19.shs_links import get_proof, openings

from .frame import LINK, MASK, assignment, frame, mask, participation

SUFFIX = "77c9f72db603895855c9fdaa59b2583d389672520b3a578d4042aef17b44ad85"
MANIFEST = blob("0x613ac9b195cf618d8ab0f2d3be98f8b9579e6658c75cbd9c93696928ec49a458")
A, E, P, T, H = 264, 296, 311, 312, 320


def signed_suffix(archive):
    path = archive / "suffix.json"
    check(path.stat().st_size <= 5_000_000, "unexpected suffix size")
    data = path.read_bytes()
    check(sha256(data).hexdigest() == SUFFIX, "different Trial 04 suffix")
    suffix = parse(data)
    check(
        suffix["synthetic"] is True and blob(suffix["manifest_pin"]) == MANIFEST,
        "different manifest",
    )
    check(
        (suffix["first_slot"], suffix["last_slot"], suffix["signed"], suffix["votes"])
        == (288, 328, 401, 319),
        "different signed history",
    )
    return array(suffix["blocks"], 41, 41)


def point_bytes(point):
    return u(point["epoch"]) + blob(point["root"])


def transition(rows, frames, finality, slot):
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
    before = rows[slot - 1]
    assigned = sorted(before["duties"])
    check(
        row["before"] == before["after"]
        and len(assigned) == 8
        and mask(assigned).bit_count() == 8,
        "different prior context",
    )
    if slot == T:
        check(assigned.pop(0) == 1, "different omitted vote")
    duty_epoch = (slot - 1) // 8
    check(
        frames[slot][5] == assigned
        and row["votes"][0]["source"] == row["before"]["justified"]
        and row["votes"][0]["target"]["root"] == rows[duty_epoch * 8]["root"],
        "different duty cohort or signed checkpoint",
    )


def opened_mask(row, frame, epoch):
    key = bytes.fromhex("0c19") + u(epoch)
    item = row["consensus"]["participation"][str(epoch)]
    value = _member(row, frame[0], key, get_proof(item, "0x" + key.hex()))
    bits = participation(value)
    reported = row["masks"][str(epoch)]
    check(
        bits == mask(reported["indices"]) and value[4:] == blob(reported["bitmap"], 8),
        "wrong native participation opening",
    )
    return bits


def weight(entries, bits):
    return sum(entry[-1] for i, entry in enumerate(entries) if (bits >> i) & 1)


def checkpoints(rows, frames, finality, incoming):
    """Read CE bitmaps in native byte order and compare the actual included voters."""
    parent = rows[P]
    proofs = openings(parent, E // 8)
    values = [
        _member(parent, frames[P][0], key, proof)
        for key, proof in zip(
            [
                bytes.fromhex("0c1a"),
                *(bytes.fromhex("0c19") + u(epoch) for epoch in (37, 38)),
                *(bytes.fromhex("0c11") + u(epoch) for epoch in (36, 37, 38)),
            ],
            proofs,
            strict=True,
        )
    ]
    check(
        values[0] == finality[P] and all(len(v) == 32 and any(v) for v in values[3:]),
        "different parent openings",
    )
    masks = {37: participation(values[1]), 38: participation(values[2])}
    for epoch, bits in masks.items():
        observed = 0
        for slot in range(8 * epoch + 1, min(P, 8 * epoch + 8) + 1):
            group = mask(frames[slot][5])
            check(not observed & group, "duplicate prior participant")
            observed |= group
        check(observed == bits, "opened participants differ")
    check(masks[37] == MASK and masks[38].bit_count() == 56, "incorrect parent masks")
    missing = MASK ^ masks[38]
    check(mask(frames[T][5]) == missing & (missing - 1), "wrong omitted slot 311 vote")
    counted = 0
    for slot in range(T + 1, H + 1):
        group = mask(frames[slot][5])
        check(not counted & group, "duplicate T voter")
        counted |= group
        if slot == H - 1:
            masks[39] = counted
    check(counted == MASK and masks[39].bit_count() == 56, "different final duty")
    weights = {epoch: weight(incoming, bits) for epoch, bits in masks.items()}
    late = {}
    for slot in (T, H):
        epoch = slot // 8 - 1
        check(
            opened_mask(rows[slot - 1], frames[slot - 1], epoch) == masks[epoch],
            "different timely mask",
        )
        added = mask(frames[slot][5])
        late[slot] = weight(incoming, added)
        check(
            (masks[epoch] & added) == 0
            and opened_mask(rows[slot], frames[slot], epoch) == masks[epoch] | added
            and num(finality[slot][121:129]) == weights[epoch] + late[slot]
            and num(finality[slot][129:137]) == 0,
            "different boundary inclusion",
        )
    check(
        sum(e[6] for e in incoming) == 2204448
        and all(3 * w > 2 * 2204448 for w in weights.values()),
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


def package(archive):
    """Return the full Link tuple and ABI bytes, NIC proof and slot-264 Prior."""
    archive = Path(archive)
    blocks = signed_suffix(archive)
    start, _, incoming, bls = prefix(archive)
    manifest = parse(fixed(archive / "manifest.json"))
    hand = parse(fixed(archive / "handover.json"))
    check(
        blob(manifest["manifest_pin"]) == MANIFEST == blob(hand["manifestPin"])
        and blob(manifest["parent"]) == HEAD
        and blob(manifest["grant"]["roster_root"]) == bls[A - 1][1][12],
        "different cutover",
    )
    prior = shs_frames.prior(bls, A, hand["targets"]["33"])
    args = assignment(manifest, incoming)
    history = shs_paths.build(bls, blocks)
    previous = blob(parse(fixed(archive / "states.json"))[-1]["randaoMix"])
    rows, frames, finality = {}, {}, {}
    for slot, row in enumerate(blocks, 288):
        rows[slot] = row
        frames[slot], finality[slot] = frame(
            row, slot, manifest, args, start[-1][0], start[4][1], previous
        )
        transition(rows, frames, finality, slot)
        previous = blob(row["mix"])
    proofs, masks, weights, late = checkpoints(rows, frames, finality, incoming)
    paths = [history.path(a, b) for a, b in ((A, E), (287, E), (E, P), (304, P))]
    roots = {slot: blob(row["root"]) for slot, row in rows.items()}
    roots[A] = blob(hand["targets"]["33"])
    roots[287] = HEAD

    def point(slot):
        return frames[slot][0], blob(rows[slot]["header_fields_hash"])

    suffix = [frames[slot] for slot in range(T, H + 1)]
    claim = _nic(rows[E], frames[E][0])
    link = (point(E), point(P), roots[304], paths, proofs, history.frontier(P), suffix)
    evidence = encode([LINK], [link])
    check(encode([LINK], decode([LINK], evidence)) == evidence, "noncanonical encoding")
    return {
        "link": link,
        "evidence": evidence,
        "claim": claim,
        "prior": prior,
        "roots": roots,
        "masks": masks,
        "weights": weights,
        "late": late,
        "manifest": MANIFEST,
        "voteCounts": [len(f[5]) for f in suffix],
    }
