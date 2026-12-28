"""Rebuild the native grouped-vote projection, including its signed sidecar commitments."""

from eth_hash.auto import keccak

from finality.codec import h, root
from reader.codec import array, blob, check, num, u, uint
from tools.r19 import native_relay as wire
from tools.r19.rotation_frames import _member, _opening
from tools.r19.shs_duty_fixture import ROLES, duty, vote_digest
from tools.r19.shs_frames import PRIOR, unpack
from tools.r19.shs_links import get_proof

FRAME = f"({wire.STATE},uint32,bytes32,bytes,bytes,uint32[],bytes[],bytes)"
LINK = f"({PRIOR},{PRIOR},bytes32,bytes[4],bytes[],bytes32[],{FRAME}[])"
FFG = bytes.fromhex("0c1a")
MASK = (1 << 64) - 1


def mask(indices):
    result, previous = 0, -1
    for index in indices:
        check(previous < uint(index, 32) < 64, "wrong voter order")
        result |= 1 << index
        previous = index
    return result


def participation(value):
    check(len(value) == 12 and value[:4] == u(8, 4), "wrong participation width")
    return int.from_bytes(value[4:], "little")


def body(context, votes):
    rows = [(1, [context])]
    if votes:
        rows.append((3, votes))
    data = bytes.fromhex("41020001") + u(len(rows), 4)
    leaves = []
    for kind, items in rows:
        data += u(kind, 2) + u(len(items), 4)
        data += b"".join(u(len(item), 4) + item for item in items)
        parent = root(
            "BodySection.v1", [h("BodyItem.v1", kind, keccak(item)) for item in items]
        )
        leaves.append(h("BodySectionLeaf.v1", kind, parent))
    return data, root("BodyRoot.v1", leaves)


def descriptor(manifest, parent, slot, proposer, body_root, signatures):
    context = h("TrialSidecarContext.v1", manifest, parent, slot, proposer, body_root)
    leaves = [
        h("NativeShsSignature.v1", i, keccak(sig)) for i, sig in enumerate(signatures)
    ]
    check(all(len(sig) == 2264 for sig in signatures), "wrong sidecar signature size")
    return h(
        "NativeShsSidecar.v1",
        1,
        context,
        len(leaves),
        2264 * len(leaves),
        root("NativeShsSignatures.v1", leaves),
    )


def assignment(manifest, incoming):
    rows = array(manifest["grant"]["rows"], 64, 64)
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


def frame(row, slot, manifest, args, network, schedule, previous_mix):
    proof = row["proofs"]
    state = unpack(blob(proof["state_fields"], 420))
    roster = blob(manifest["grant"]["roster_root"])
    pin = blob(manifest["manifest_pin"])
    proposer = uint(row["proposer_index"], 32)
    check(
        proposer < 64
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
    count = 0 if slot == 288 else (7 if slot == 312 else 8)
    votes = array(row["votes"], count, count)
    indices = [vote["index"] for vote in votes]
    mask(indices)
    signatures, items = [], []
    parent = blob(row["parent"])
    for vote in votes:
        digest = vote_digest(network, roster, vote)
        check(
            vote["slot"] == slot - 1
            and blob(vote["head"]) == parent
            and vote["input"] == votes[0]["input"],
            "different grouped vote",
        )
        index = vote["index"]
        signatures.append(
            duty(vote["duty"], 1, slot - 1, slot, index, digest, *args)[-1]
        )
        items.append(b"SHV1" + u(index, 4) + blob(vote["input"], 152))
    encoded, body_root = body(blob(row["context"], 128), items)
    desc = descriptor(pin, parent, slot, proposer, body_root, [randao, *signatures])
    header = blob(row["header"], None)
    check(
        encoded == blob(row["body"], None)
        and body_root == blob(row["body_root"]) == header[248:280]
        and header[120:216] == opening + desc + pin
        and blob(row["sidecar"]["descriptor"]) == desc
        and row["sidecar"]["count"] == 1 + len(votes)
        and row["sidecar"]["bytes"] == 2264 * (1 + len(votes))
        and header[280:312] == root("TxResults.v1", [])
        and num(header[316:318]) == 1,
        "different body, order or sidecar",
    )
    finality = get_proof(proof["finality"], "0x0c1a")
    value = _member(row, state, FFG, finality)
    check(len(value) == 145, "wrong finality record")
    return (
        state,
        proposer,
        opening,
        proposal,
        randao,
        indices,
        signatures,
        finality,
    ), value
