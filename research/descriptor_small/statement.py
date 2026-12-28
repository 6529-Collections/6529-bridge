"""Reconstruct the ordered frame and duty statements from the sealed synthetic inputs."""

import json
from hashlib import sha256
from struct import pack

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.daily_cost import hx
from tools.r19.sepolia import raw
from tools.r19.shs_cost import OPENINGS, PREFIX, REGISTERED, fixed, source
from tools.r19.shs_frames import frame
from tools.r19.shs_link_cost import REGISTERED_LINK_SHA
from tools.r19.shs_links import CASES, LINK, RUNS

EXPECTED = "0x4e188208ad7c336858c1cdaf0de4f9b0aeb453cf1a2f98c2f7a12db15b7e199e"
ALTERED = "0xefd9f448c53938b031a108b906d5b3d9d03155c9a0b3f0ef3d310dbdf5bb2e4c"
PROFILE_SHA = "ed66ac8c23d5f244da54a6979485e124abe1f4aa3dae91a5eed236c0a6dec844"
METADATA_SHA = "83db91da00860f775d06448384d28ae3432ce2516c9c50c281a4afd017a9f825"
SIG_SHA = "2aa7827012550fc8fba34f815d96a6a5ca8efe11ac1d2adc3a0e5d727cb70cb3"


def digest(records):
    check(
        len(records) == 9 and all(len(record) == 192 for record in records),
        "expected nine frame records",
    )
    return tag("Pilot.DescriptorFrames.v1", 9, *records)


def tag(name, *args):
    return keccak(
        keccak(("6529." + name).encode())
        + b"".join(arg.to_bytes(32, "big") if type(arg) is int else arg for arg in args)
    )


def sidecar_hash(bind, sidecar):
    n = len(sidecar)
    check(
        n in (1, 2) and all(len(sig) == 2264 for sig in sidecar),
        "different sidecar width",
    )
    nodes = [
        tag("NativeShsSignature.v1", i, keccak(sig)) for i, sig in enumerate(sidecar)
    ]
    top = nodes[0] if n == 1 else tag("MerkleNode.v1", *nodes)
    root = tag("NativeShsSignatures.v1", n, top)
    return tag("NativeShsSidecar.v1", 1, bind, n, n * 2264, root)


def describe(row, manifest, sidecar):
    bind = tag(
        "TrialSidecarContext.v1",
        manifest,
        raw(row["parent"]),
        row["slot"],
        row["proposer_index"],
        raw(row["body_root"]),
    )
    descriptor = sidecar_hash(bind, sidecar)
    check(
        descriptor == raw(row["header"])[152:184]
        and hx(descriptor) == row["sidecar"]["descriptor"]
        and hx(bind) == row["sidecar"]["context"],
        "different sidecar",
    )
    return descriptor


def packet_02b():
    starts, epochs, packets = decode(
        RUNS, fixed(PREFIX.with_name("links-02.abi"), REGISTERED_LINK_SHA)
    )
    check(list(zip(starts, epochs, strict=True)) == CASES, "wrong cases")
    packet = packets[1]
    (link,) = decode([LINK], packet)
    check(
        encode([LINK], [link]) == packet
        and link[0][0][2] == 296
        and link[1][0][2] == 311,
        "packet",
    )
    return packet, link


def inputs(rows):
    packet, link = packet_02b()
    _, day, heads = decode(
        OPENINGS, fixed(PREFIX.with_name("trial-02.abi"), REGISTERED.day_sha)
    )
    compact, full, sigs = [], [], []
    for i, (r, f) in enumerate(zip(rows[24:33], link[-1], strict=True)):
        check(frame(r) == f and r["slot"] == 312 + i, "different frame")
        state, proposer, opening, proposal, randao, _voter, vote, finality = f
        side = [randao] + ([vote] if vote else [])
        sigs.extend([proposal] + side)
        descriptor = describe(r, REGISTERED.manifest, side)
        head = (proposer, opening, descriptor, keccak(proposal))
        compact.append((head, raw(r["proofs"]["state_commitment"])))
        full.append((head, state, finality))
    base = tuple(
        map(
            raw,
            (rows[23]["root"], rows[16]["root"], rows[24]["seed_mix"], rows[23]["mix"]),
        )
    )
    check(len(sigs) == 24 and all(len(s) == 2264 for s in sigs), "wrong signature list")
    return day, heads, packet, base, compact, (*link[:6], full), b"".join(sigs)


def archive_check(rows, day, doc, compact, sigs):
    # Use the independently pinned configuration and assignment. Rebuild
    # each native message and physical leaf from the signed archive.
    frames, metadata = bytearray(), bytearray()
    network = raw(rows[24]["header"])[4:36]
    pin, grant = raw(doc["config"]), raw(doc["grant"])
    cursor = 0
    for index, row in enumerate(rows[24:33]):
        slot = 312 + index
        (proposer, _opening, desc, detached), _state = compact[index]
        parent, body = raw(row["parent"]), raw(row["body_root"])
        votes = row["votes"]
        frames += (
            pack(">QII", slot, 1 + len(votes), proposer)
            + REGISTERED.manifest
            + parent
            + body
            + desc
            + detached
        )
        claims = [
            (
                2,
                proposer,
                slot,
                tag("ChainProposal.v1", network, slot, raw(row["root"])),
            ),
            (3, proposer, slot, tag("ChainRandao.v1", network, slot // 8)),
        ]
        if votes:
            ix = votes[0]["index"]
            claims.append(
                (
                    1,
                    ix,
                    slot - 1,
                    tag(
                        "ChainVote.v1",
                        network,
                        slot - 1,
                        parent,
                        38,
                        raw(rows[16]["root"]),
                        39,
                        raw(rows[24]["root"]),
                        day[1],
                    ),
                )
            )
        indexed = keccak(b"6529.Pilot.IndexedLeanXmssBatch.v1") + len(claims).to_bytes(
            32, "big"
        )
        for role, ix, duty, digest in claims:
            ident, first, count, keys = day[2][ix]
            pk = keys[role - 1]
            leaf = duty - first
            signature = sigs[cursor : cursor + 2264]
            check(
                leaf == int.from_bytes(signature[:4], "big") and 0 <= leaf < count,
                "physical leaf",
            )
            cursor += 2264
            metadata += (
                pk
                + pack(">QQQB", first, count, duty, role)
                + pin
                + grant
                + ident
                + digest
            )
            message = b"6529SHS1" + tag(
                "NativeDuty.v1", pin, grant, role, duty, ident, leaf, digest
            )
            indexed += pk[20:] + pk[:20] + message + pack(">I", leaf) + bytes(12)
        record = (
            slot.to_bytes(32, "big")
            + (len(claims) - 1).to_bytes(32, "big")
            + raw(row["sidecar"]["context"])
            + desc
            + detached
            + keccak(indexed)
        )
        check(
            hx(indexed) == doc["frames"][index]["indexedPreimage"]
            and hx(record) == doc["frames"][index]["frameBytes"],
            "different indexed claim",
        )
    expected = bytes(frames + metadata)
    check(
        cursor == len(sigs) and sha256(expected).hexdigest() == METADATA_SHA,
        "wrong guest metadata",
    )
    return expected


def prepare(archive, profile):
    doc = json.loads(fixed(profile / "02b.json", PROFILE_SHA))
    check(
        doc["public32"] == EXPECTED and doc["rows"] == 24 and doc["profile"] == "02b",
        "wrong control",
    )
    records = [raw(row["frameBytes"]) for row in doc["frames"]]
    check(
        hx(digest(records)) == EXPECTED
        and keccak(raw(doc["publicPreimage"])) == raw(EXPECTED),
        "different public claim",
    )
    rows = source(archive, REGISTERED)["blocks"]
    day, heads, packet, base, compact, full, sigs = inputs(rows)
    metadata = archive_check(rows, day, doc, compact, sigs)
    check(fixed(profile / "02b.sig", SIG_SHA) == sigs, "different ordered signatures")
    check(
        fixed(profile / "02b.expected", METADATA_SHA) == metadata,
        "different expected duties",
    )
    return rows, records, day, heads, packet, base, compact, full, sigs, metadata
