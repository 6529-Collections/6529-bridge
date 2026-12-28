"""Exact 0c29/0002 registration proof against an independently finalized observation."""

from eth_abi import encode as abi
from eth_hash.auto import keccak

from finality.codec import h, hx
from identity.verify import member
from reader.codec import check, num, u, uint
from research.r20.model import START, STEP, commitment
from tools.r19.native_relay import DAY_MS, FIX_MS, STATE
from tools.r19.shs_frames import unpack

from .codec import KEY_TAG, V2, decode, verify
from .day2_pin import CONTEXT, NETWORK, OBSERVATION

HEADER = bytes.fromhex("411400010001")
ROSTER = bytes.fromhex("0c17")
ZERO = bytes(32)
STATE_TAG = keccak(b"6529.State.v2")


def _state(proof):
    check(
        type(proof) is bytes
        and 458 <= len(proof) <= 16384
        and proof.startswith(HEADER),
        "wrong StateProof header",
    )
    state = unpack(proof[38:458])
    encoded = abi(["bytes32", STATE], [STATE_TAG, state])
    words = tuple(encoded[i : i + 32] for i in range(0, len(encoded), 32))
    return state, words


def member_v2(proof, fields, words, key):
    """Open only 0c29 v2 registration membership. Checkpoint authentication is external."""
    _, actual = _state(proof)
    check(
        len(fields) == 32 and fields == proof[6:38] and actual == tuple(words),
        "different proof state",
    )
    check(
        type(key) is bytes and len(key) == 6 and key[:2] == KEY_TAG, "wrong plan family"
    )
    tree = proof[458:]
    check(
        len(tree) >= 56 + 211 + 40
        and tree[0] == 2
        and num(tree[1:9]) > 0
        and h("RegistrationRoot.v1", num(tree[1:9]), tree[9:41]) == actual[7],
        "wrong registration root",
    )
    check(
        tree[41:56] == u(6, 4) + key + b"\x01" + u(211, 4), "wrong plan key or length"
    )
    value, tail = tree[56:267], tree[267:]
    check(value[:4] == V2 and value[44:48] == key[2:], "wrong plan schema or day")
    depth, bits, count = num(tail[:2]), num(tail[4:36]), num(tail[36:40])
    check(
        tail[2:4] == b"\x01\x00"
        and depth <= 256
        and bits.bit_count() == count
        and not bits % (1 << (256 - depth))
        and len(tail) == 40 + 32 * count,
        "wrong path encoding",
    )
    # Siblings appear deepest first. A zero bit in the bitmap denotes an empty node.
    path = h("StatePath.v1", key)
    node = h("StateLeaf.v1", path, keccak(value))
    offset = 40
    for bit in range(256 - depth, 256):
        sibling = ZERO
        if bits & (1 << bit):
            sibling = tail[offset : offset + 32]
            check(sibling != ZERO, "explicit empty sibling")
            offset += 32
        left, right = (sibling, node) if num(path) & (1 << bit) else (node, sibling)
        node = h("StateNode.v1", left, right)
    check(node == tree[9:41], "different membership path")
    return value


def open_finalized(
    observation,
    plan_proof,
    roster_proof,
    entries,
    expected,
    *,
    accepted,
    network,
    verifier_version=20,
    genesis_ms=START,
    slot_ms=STEP,
    fix_ms=FIX_MS,
):
    """Compare two openings with a trusted archive entry and the fixing context.

    accepted is a previously read archive.observation(blockRoot), never a value
    computed from the untrusted witness. The caller pins the archive and schedule.
    """
    check(
        type(accepted) is bytes
        and len(accepted) == 32
        and any(accepted)
        and accepted == commitment(observation),
        "no matching finalized observation",
    )
    selected, realized, supported, voters = observation
    (
        net,
        block,
        state_root,
        epoch,
        slot,
        height,
        when,
        rule,
        schedule,
        old,
        _,
        version,
    ) = selected
    check(
        len(network) == 32
        and network != ZERO
        and network == net
        and version == verifier_version > 0
        and 0 < height <= slot <= epoch * 8 < realized
        and rule == expected.rule_version
        and (rule == 20 or network == NETWORK)
        and schedule == expected.schedule_root
        and voters == old == expected.previous_root
        and old != ZERO,
        "wrong origin, fixing prefix or voting roster",
    )
    if network == NETWORK:
        check(
            accepted == OBSERVATION
            and expected == CONTEXT
            and (genesis_ms, slot_ms, fix_ms) == (START, STEP, FIX_MS)
            and (version, epoch, slot, height, realized, supported)
            == (24, 33, 264, 264, 280, 287),
            "outside pinned synthetic trial",
        )
    check(
        0 < uint(slot_ms) <= DAY_MS
        and uint(fix_ms) < DAY_MS
        and 0 < uint(genesis_ms) <= (expected.day - 1) * DAY_MS + fix_ms
        and genesis_ms + slot * slot_ms == when
        and when // DAY_MS + 1 == expected.day
        and when % DAY_MS >= fix_ms
        and slot < realized <= supported < expected.activation_slot
        and expected.activation_slot
        == (expected.day * DAY_MS - genesis_ms + slot_ms - 1) // slot_ms,
        "missing old-day authorization",
    )
    state, words = _state(plan_proof)
    fields = plan_proof[6:38]
    check(
        keccak(b"".join(words)) == state_root
        and h("BlockRoot.v1", 1, state_root, fields) == block
        and state[:5] == (network, rule, height, when, slot // 8)
        and state[11] == old
        and state[13] == expected.activation_slot
        and state[16] == schedule,
        "different checkpoint",
    )
    day = u(expected.day, 4)
    key = KEY_TAG + day
    value = member_v2(plan_proof, fields, words, key)
    check(decode(key, value).roster_root == state[12], "different successor root")
    check(
        type(roster_proof) is bytes
        and 458 + 56 + 101 + 40 <= len(roster_proof) <= 16384
        and roster_proof[:458] == plan_proof[:458],
        "different roster proof header",
    )
    roster_ce = (
        ROSTER + b"\x00\x01" + member(hx(roster_proof), fields, words, ROSTER + day)
    )
    return verify(key, value, entries, expected, roster_ce=roster_ce)
