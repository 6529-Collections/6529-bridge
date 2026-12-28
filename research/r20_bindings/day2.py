"""Offline comparison with the six-seat 0c29/0002 archive and an accepted V24 checkpoint."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from finality.codec import h, hx
from identity.verify import member
from reader.codec import blob, check, parse, u
from research.r20.day_one_check import (
    OLD_KEY,
    PLAN_KEY,
    ROSTER_KEY,
    PublicBlock,
    entries,
)
from research.r20.model import OBS
from research.r20_native.day2 import load
from research.r20_native.replay import describe
from tools.r19.state_fixture import verify_absent

from .codec import Columns, columns, verify
from .day2_pin import CONTEXT, FIX, NETWORK, NEXT, OLD, PIN, PROFILE
from .opening import _state, member_v2, open_finalized

CLOSED = "a4490b6246bab14abf125a3b49653f687296a67ff9d59ac65e9d40261df2c870"
RECEIPT = "00f8eee888a3358a1ff6b37f131861e354c09434e830b7259028189975c1af35"


@dataclass(frozen=True)
class Review:
    previous: Columns
    current: Columns
    value: bytes
    plan_proof: bytes
    roster_proof: bytes
    selected: bytes
    realized: bytes


def _header(frame, table, label):
    proof = table[label]
    state, words = _state(proof)
    slot, block, state_root, _ = describe(frame)
    fields = proof[6:38]
    check(
        state == frame[1]
        and slot == state[2]
        and keccak(b"".join(words)) == state_root
        and h("BlockRoot.v1", 1, state_root, fields) == block,
        "different signed frame or opening",
    )
    return block, fields, words


def _check_lists(previous, current):
    old = previous.roster
    new = current.roster
    check(
        old.root == OLD
        and old.day == 20746
        and new.day == CONTEXT.day
        and old.count == new.count == 6
        and old.flags == new.flags == old.f == new.f == 0
        and old.w == old.x == 106500
        and new.w == new.x == 135000
        and previous.pairs == current.pairs
        and previous.weights_hash != current.weights_hash,
        "different seat assignments, flags or weights",
    )


def audit(directory):
    """Check pinned signed inputs and state openings. Finality verification is external."""
    directory = Path(directory)
    raw = (directory / "CLOSED.json").read_bytes()
    check(sha256(raw).hexdigest() == CLOSED, "different sealed trial")
    hashes = parse(raw)["sha256"]
    check(
        len(hashes) == 446 and hashes["profile.json"] == PROFILE, "wrong pre-vote pin"
    )
    clock, pin, initial, lists, frames, openings = load(directory)
    check(
        pin == PIN
        and initial[-1][0] == NETWORK
        and initial[-1][11] == OLD
        and initial[4][:2] == (FIX, NEXT)
        and clock.slot_ms == 300000
        and len(frames) == 344,
        "different signed clock or bootstrap",
    )
    _, fields, words = _header(frames[262], openings[263], PLAN_KEY)
    for label in (PLAN_KEY, ROSTER_KEY):
        verify_absent(PublicBlock(fields, words), blob(label, 6), openings[263][label])
    table = openings[264]
    selected, fields, words = _header(frames[263], table, PLAN_KEY)
    key = bytes.fromhex(PLAN_KEY[2:])
    value = member_v2(table[PLAN_KEY], fields, words, key)

    def roster(label, day):
        raw = member(hx(table[label]), fields, words, bytes.fromhex(label[2:]))
        return entries(day, lists[day], bytes.fromhex("0c170001") + raw)

    previous = columns(roster(OLD_KEY, 20746))
    new = roster(ROSTER_KEY, 20747)
    current = verify(key, value, new.entries, CONTEXT, roster_ce=new.ce)
    _check_lists(previous, current)

    # In this gapless trial the successor rule enters only at slot 288.
    for slot in range(264, len(frames) + 1):
        state = frames[slot - 1][1]
        expected_state = (1, OLD, FIX) if slot < 288 else (2, new.root, NEXT)
        check(
            (state[1], state[11], state[16]) == expected_state,
            "different native day crossing",
        )
        if slot < 288:
            check(state[12:14] == (new.root, 288), "different next roster or slot")
        data = openings[slot]
        _, fields, words = _header(frames[slot - 1], data, PLAN_KEY)
        check(
            member_v2(data[PLAN_KEY], fields, words, key) == value
            and member(hx(data[ROSTER_KEY]), fields, words, blob(ROSTER_KEY, 6))
            == new.ce[4:],
            "different plan or roster after the fix",
        )

    # The finalized point of the native 0c1a preimage names the selected state.
    realized, fields, words = _header(frames[279], openings[280], "0x0c1a")
    ffg = member(hx(openings[280]["0x0c1a"]), fields, words, bytes.fromhex("0c1a"))
    check(
        len(ffg) == 145 and ffg[81:121] == u(33) + selected,
        "different native finalization",
    )
    return Review(
        previous, current, value, table[PLAN_KEY], table[ROSTER_KEY], selected, realized
    )


def check_observation(directory, observation, *, accepted):
    """Require the separately accepted V24 observation for the same signed E and T."""
    return _match(audit(directory), observation, accepted)


def _match(review, observation, accepted):
    check(
        observation[0][1] == review.selected and observation[0][10] == review.realized,
        "different selected or realization root",
    )
    result = open_finalized(
        observation,
        review.plan_proof,
        review.roster_proof,
        review.current.roster.entries,
        CONTEXT,
        accepted=accepted,
        network=NETWORK,
        verifier_version=24,
    )
    check(result == review.current, "different verified columns")
    return result


def read_receipt(path):
    """Read the pinned offline receipt without accepting a self-reported commitment."""
    raw = Path(path).read_bytes()
    check(sha256(raw).hexdigest() == RECEIPT, "different receipt")
    entry = parse(raw)["candidate"]["observations"][0]
    data = blob(entry["abi"], 480)
    accepted = blob(entry["stored"])
    (observation,) = decode([OBS], data)
    check(
        encode([OBS], [observation]) == data and keccak(data) == accepted,
        "different observation encoding",
    )
    return observation, accepted


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    review = audit(args.directory)
    if args.receipt is not None:
        observation, accepted = read_receipt(args.receipt)
        _match(review, observation, accepted)
        print("V24 commitment", hx(accepted))
    print("CE SHA-256", sha256(review.value).hexdigest())
    print("selected", hx(review.selected), "realized", hx(review.realized))
    for c in (review.previous, review.current):
        r = c.roster
        print(
            "day", r.day, "flags", r.flags, "W/X/F", r.w, r.x, r.f, "root", hx(r.root)
        )
        print("pairs", hx(c.pairs_hash), "weights", hx(c.weights_hash))
