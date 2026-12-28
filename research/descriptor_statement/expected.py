"""Reconstruct the nine proposed inputs from the same archive as the direct verifier."""

import json
from hashlib import sha256

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.seats_input.frame import descriptor
from tools.r19.sepolia import raw
from tools.r19.shs_cost import STATE, check_snapshot, tagged

POINT = "(uint64,bytes32)"
FFG = f"(uint8,{POINT},{POINT},{POINT},uint64,uint64,uint64)"
ROW = "(uint64,uint32,bytes32,bytes32,bytes32,bytes32)"
WORK = (
    f"({STATE},{FFG},(uint64,uint64,uint64,bool),(uint64,bytes32[10]),"
    f"bytes32,bytes32,bytes32,bytes32,bytes32,bytes,uint64,uint64,{ROW}[9])"
)

PINS = {
    1000: "af1b4f1a1c559f63d865088df2e55a08e692b0bae15afeee9d1302db877b93b0",
    2000: "e55551f28910f010f4a8ea6056a146e48ebdbab1bca08b782522ffbde9a6ecd9",
    4096: "a612fd54f40bb36008eecdc4f6eccfb0433aa117fa808acf7c6b7c07066bf0ff",
}
GUEST_PROOFS = {
    1000: "c644ee7a2544c069b88190ba23d73c5fc37f8164f2f0e8120a99f2e63053a078",
    2000: "9014bb4d2a5f01986c937c43554f292f34d765443f559bf7ac5f923403789225",
}


def validate(row):
    """Check the exact format of the external prover's expected ABI."""
    slot, count = row["slot"], row["sidecarCount"]
    inputs = raw(row["indexedPreimage"])
    check(
        inputs[:32] == keccak(b"6529.Pilot.IndexedLeanXmssBatch.v1")
        and int.from_bytes(inputs[32:64], "big") == count + 1
        and len(inputs) == 64 + 96 * (count + 1)
        and len(row["voterIndices"]) == count - 1
        and keccak(inputs) == raw(row["indexed32ForFrame"]),
        "different indexed duties",
    )
    value = (
        slot,
        count,
        raw(row["context"]),
        raw(row["descriptor"]),
        raw(row["detachedProposalSignatureHash"]),
        keccak(inputs),
    )
    check(encode([ROW], [value]) == raw(row["frameBytes"]), "wrong frame layout")
    return value


def load_reference(size, path):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == PINS[size], "different guest expectation")
    doc = json.loads(data)
    rows = tuple(validate(f) for f in doc["frames"])
    check(
        [r[0] for r in rows] == list(range(312, 321))
        and sum(r[1] + 1 for r in rows) == doc["rows"] == 9 * (size // 8) + 17
        and raw(doc["publicPreimage"])
        == encode(
            ["bytes32", "uint256", ROW + "[9]"],
            [keccak(b"6529.Pilot.DescriptorFrames.v1"), 9, rows],
        )
        and keccak(raw(doc["publicPreimage"])) == raw(doc["public32"]),
        "different guest input",
    )
    return doc, rows


def compressed(source, doc):
    """Check every original sidecar against the requested commitment before omitting it."""
    frames = []
    manifest = source["manifest"]
    check(raw(doc["manifest"]) == manifest, "wrong enrollment")
    for slot, (f, ref) in enumerate(
        zip(source["frames"], doc["frames"], strict=True), 312
    ):
        state, proposer, opening, primary, reveal, voters, hashes, finality = f
        parent = source["roots"][slot - 1]
        vote_bytes = source["votes"][slot]
        body = raw(ref["bodyRoot"])
        context = tagged(
            "6529.TrialSidecarContext.v1",
            ["bytes32", "bytes32", "uint64", "uint32", "bytes32"],
            [manifest, parent, slot, proposer, body],
        )
        sidecar = descriptor(
            manifest, parent, slot, proposer, body, [reveal, *vote_bytes]
        )
        check(
            slot == ref["slot"] == state[2]
            and proposer == ref["proposerIndex"]
            and list(voters) == ref["voterIndices"]
            and [keccak(s) for s in vote_bytes] == list(hashes)
            and parent == raw(ref["parent"])
            and context == raw(ref["context"])
            and sidecar == raw(ref["descriptor"])
            and keccak(primary) == raw(ref["detachedProposalSignatureHash"]),
            "different original signatures",
        )
        frames.append(
            (state, proposer, opening, sidecar, keccak(primary), voters, finality)
        )
    return frames


def inspect_work(encoded, source, rows, slot):
    (w,) = decode([WORK], encoded)
    check(encode([WORK], [w]) == encoded, "noncanonical continuation")
    (
        selected,
        ffg,
        totals,
        frontier,
        head,
        target,
        _,
        _,
        _,
        seen,
        support,
        endorsing,
        history,
    ) = w
    check_snapshot(selected, source["meta"][0][0], source["roots"][296], 0)
    filled = slot - 311
    check(
        frontier[0] == slot
        and head == source["roots"][slot]
        and target == source["roots"][304 if slot == 311 else 312]
        and history[:filled] == rows[:filled]
        and not any(encode([ROW], [r]).strip(b"\x00") for r in history[filled:]),
        "different public computation",
    )
    weight = source["weights"]
    check(totals == (weight[37], weight[37], 0, True), "weight profile")
    check(
        support == (weight[38] if slot >= 312 else 0)
        and endorsing == (weight[39] if slot == 320 else 0),
        "support timing",
    )
    if 312 <= slot < 320:
        check(ffg[3] == (37, selected[1]), "wrong realized endpoint")
    if slot == 320:
        check(
            all(b == 255 for b in seen) and ffg[2] == (39, target), "unfinished support"
        )
    return w
