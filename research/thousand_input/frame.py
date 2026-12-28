"""Bind archived SHS duties to enrolled positions, native statements and sidecar order."""

from eth_hash.auto import keccak

from finality.codec import h, root
from reader.codec import array, blob, check, num, u, uint
from research.seats_input.frame import FFG, descriptor
from tools.r19.rotation_frames import _member, _opening
from tools.r19.shs_duty_fixture import ROLES, duty, vote_digest
from tools.r19.shs_frames import unpack
from tools.r19.shs_links import get_proof

from .codec import body, mask, parse_body

N = 1000
A, E, P, T, H = 264, 296, 311, 312, 320
LANES = u(2, 4) + b"".join(
    u(lane, 1) + u(0) + u(fee, 16)
    for lane, fee in ((1, 0x9184E72A0000), (2, 0x174876E8000))
)


def assignment(manifest, incoming, seats=N):
    """Use the existing grant as duty metadata. Enrollment is a separate check."""
    check(seats % 8 == 0 and seats >= 24, "expected full duty cohorts")
    rows = array(manifest["grant"]["rows"], seats, seats)
    grants = []
    for i, (g, entry) in enumerate(zip(rows, incoming, strict=True)):
        check(
            g["index"] == i
            and blob(g["key_id"]) == entry[3]
            and entry[1]
            and not entry[2]
            and entry[6] > 0
            and (g["first_slot"], g["slot_count"]) == (288, 64),
            "different trial assignment",
        )
        grants.append((entry[3], 288, 64, tuple(blob(g[role], 40) for role in ROLES)))
    return grants, blob(manifest["config"]["pin"]), blob(manifest["grant"]["pin"])


def group(row, network, roster, slot, args):
    seats = len(args[0])
    cohort = seats // 8
    count = 0 if slot == 288 else cohort - int(slot == T)
    votes = array(row["votes"], count, count)
    indices = [vote["index"] for vote in votes]
    mask(indices, seats)
    signatures, pairs = [], []
    for vote in votes:
        check(
            vote["slot"] == slot - 1
            and vote["head"] == row["parent"]
            and vote["input"] == votes[0]["input"],
            "different vote group",
        )
        digest = vote_digest(network, roster, vote)
        index = vote["index"]
        signatures.append(
            duty(vote["duty"], 1, slot - 1, slot, index, digest, *args)[-1]
        )
        pairs.append((blob(vote["input"], 152), index))
    context = blob(row["context"], 128)
    raw = blob(row["body"], 314 + cohort if votes else 146)
    encoded, body_root = body(context, pairs, seats)
    check(
        encoded == raw and parse_body(raw, seats) == (context, pairs),
        "different canonical SHV2 body",
    )
    return indices, signatures, body_root


def frame(row, slot, manifest, args, network, schedule, previous_mix):
    proof = row["proofs"]
    state = unpack(blob(proof["state_fields"], 420))
    roster = blob(manifest["grant"]["roster_root"])
    pin = blob(manifest["manifest_pin"])
    proposer = uint(row["proposer_index"], 32)
    check(
        proposer < len(args[0])
        and state[0] == network
        and state[1] == 2
        and state[2] == row["height"] == row["slot"] == slot
        and state[11] == blob(row["roster"]) == roster
        and state[12:14] == (bytes(32), 0)
        and state[16] == schedule
        and args[0][proposer][0] == blob(row["proposer_id"]),
        "wrong signed slot or roster",
    )
    opening = blob(row["opening"])
    _opening(manifest["grant"]["rows"][proposer], slot, opening)
    check(
        blob(row["previous_mix"]) == previous_mix
        and blob(row["mix"]) == h("ChainRandaoMix.v1", previous_mix, keccak(opening)),
        "wrong RANDAO reveal",
    )
    randao = duty(
        row["randao"],
        3,
        slot,
        slot,
        proposer,
        h("ChainRandao.v1", network, slot // 8),
        *args,
    )[-1]
    proposal = duty(
        row["proposal"],
        2,
        slot,
        slot,
        proposer,
        h("ChainProposal.v1", network, slot, blob(row["root"])),
        *args,
    )[-1]
    indices, signatures, body_root = group(row, network, roster, slot, args)
    desc = descriptor(
        pin, blob(row["parent"]), slot, proposer, body_root, [randao, *signatures]
    )
    header = blob(row["header"], 468)
    check(
        body_root == blob(row["body_root"]) == header[248:280]
        and header[120:216] == opening + desc + pin
        and blob(row["sidecar"]["descriptor"]) == desc
        and row["sidecar"]["count"] == 1 + len(indices)
        and row["sidecar"]["bytes"] == 2264 * (1 + len(indices))
        and header[280:312] == root("TxResults.v1", [])
        and num(header[316:318]) == 1
        and header[318:-96] == LANES,
        "different body or sidecar",
    )
    finality = get_proof(proof["finality"], "0x0c1a")
    value = _member(row, state, FFG, finality)
    check(len(value) == 145, "wrong finality record")
    result = (
        state,
        proposer,
        opening,
        proposal,
        randao,
        indices,
        [keccak(s) for s in signatures],
        finality,
    )
    return result, value, signatures
