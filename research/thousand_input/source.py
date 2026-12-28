"""Extract the specific closed Trial 05 witness for the staged SHS link."""

import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode

from reader.codec import _unique, array, blob, check, parse, u
from tools.r19 import shs_frames, shs_paths
from tools.r19.rotation_frames import _nic

from .frame import A, E, H, P, T, assignment, frame
from .tally import checkpoints, transition
from .wire import LINK

SUFFIX = "ecf2ff83f6ecec3d721858055408689fd4105e76633388c528940ef2dd651c0f"
MANIFEST = blob("0x5f7d37a8b1812e1a5aaaaed06733f189bf01bffbd42c05ecfaff73f882eb246e")
PACKED = {
    "bodies.bin": "ea3a03c6eb7f8e42213bef9efb0c26f5b43afa32a714bee1e3043527bf283a4f",
    "proposals.bin": "99d9d71a44e97ea91c1c604ed3fd1153f5efd138506284bcbcce0bf65953fb90",
    "sidecars.bin": "ee0257de885fb838ca83c5b6614d9327a0b3291cd33f7c4399b5c8b416579c5f",
}


def compare_stream(stream, records, pin):
    """Read by expected record length, never by an untrusted size field."""
    digest = sha256()
    for slot, raw in enumerate(records, 288):
        packed = u(len(raw), 4) + raw
        observed = stream.read(len(packed))
        check(observed == packed, f"different raw record at slot {slot}")
        digest.update(observed)
    check(not stream.read(1), "trailing raw records")
    check(digest.hexdigest() == pin, "different raw archive")


def projections(blocks, name):
    for row in blocks:
        if name == "bodies.bin":
            yield blob(row["body"], None)
        elif name == "proposals.bin":
            yield blob(row["proposal"]["signature"], 2264)
        else:
            check(name == "sidecars.bin", "unknown packed stream")
            yield blob(row["randao"]["signature"], 2264) + b"".join(
                blob(vote["duty"]["signature"], 2264) for vote in row["votes"]
            )


def signed_suffix(archive):
    path = archive / "suffix.json"
    check(path.stat().st_size <= 96_000_000, "unexpected suffix size")
    data = path.read_bytes()
    check(sha256(data).hexdigest() == SUFFIX, "different Trial 05 suffix")
    # This one signed projection exceeds the general 5 MB JSON reader limit.
    suffix = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    check(
        suffix["synthetic"] is True and blob(suffix["manifest_pin"]) == MANIFEST,
        "different manifest",
    )
    check(
        (suffix["first_slot"], suffix["last_slot"], suffix["signed"], suffix["votes"])
        == (288, 320, 4065, 3999),
        "different signed history",
    )
    blocks = array(suffix["blocks"], 33, 33)
    for name, pin in PACKED.items():
        with (archive / name).open("rb") as stream:
            compare_stream(stream, projections(blocks, name), pin)
    return blocks


def predecessor(archive):
    """Use the pinned predecessor and its existing 1,000-entry roster reader."""
    from research.thousand_prefix import package as prefix
    from research.thousand_prefix.source import CONFIG, HEAD, fixed

    start, _, incoming, bls = prefix(archive)
    manifest = parse(fixed(archive / "manifest.json"))
    hand = parse(fixed(archive / "handover.json"))
    check(
        blob(manifest["manifest_pin"]) == MANIFEST == blob(hand["manifestPin"])
        and manifest["trial_id"] == 5
        and manifest["wire_version"] == 1
        and manifest["synthetic"] is True
        and blob(manifest["config"]["pin"]) == CONFIG
        and blob(manifest["parent"]) == HEAD
        and sum(e[6] for e in incoming) == 254_872_500
        and blob(manifest["grant"]["roster_root"]) == bls[A - 1][1][12],
        "different cutover",
    )
    prior = shs_frames.prior(bls, A, hand["targets"]["33"])
    args = assignment(manifest, incoming)
    previous = blob(parse(fixed(archive / "states.json"))[-1]["randaoMix"])
    roots = {A: blob(hand["targets"]["33"]), 287: HEAD}
    return start, incoming, bls, manifest, prior, args, previous, roots


def package(archive):
    """Return a checked offline projection, anchored to the separately pinned prefix."""
    archive = Path(archive)
    blocks = signed_suffix(archive)
    return reconstruct(blocks, predecessor(archive))


def reconstruct(blocks, previous_state):
    """Reconstruct the witness after the caller has verified both pins."""
    start, incoming, bls, manifest, prior, args, previous, roots = previous_state
    history = shs_paths.build(bls, blocks)
    rows, frames, finality, votes = {}, {}, {}, {}
    for slot, row in enumerate(blocks, 288):
        rows[slot] = row
        frames[slot], finality[slot], signatures = frame(
            row, slot, manifest, args, start[-1][0], start[4][1], previous
        )
        if T <= slot <= H:
            votes[slot] = signatures
        transition(rows, frames, finality, slot, len(incoming))
        previous = blob(row["mix"])
    proofs, masks, weights, late = checkpoints(rows, frames, finality, incoming)
    paths = [history.path(a, b) for a, b in ((A, E), (287, E), (E, P), (304, P))]
    roots = roots | {slot: blob(row["root"]) for slot, row in rows.items()}

    def point(slot):
        return frames[slot][0], blob(rows[slot]["header_fields_hash"])

    suffix = [frames[slot] for slot in range(T, H + 1)]
    claim = _nic(rows[E], frames[E][0])
    meta = (point(E), point(P), roots[304], paths, proofs, history.frontier(P))
    link = (*meta, suffix)
    evidence = encode([LINK], [link])
    check(encode([LINK], decode([LINK], evidence)) == evidence, "noncanonical encoding")
    return {
        "meta": meta,
        "frames": suffix,
        "votes": votes,
        "link": link,
        "evidence": evidence,
        "claim": claim,
        "prior": prior,
        "roots": roots,
        "masks": masks,
        "weights": weights,
        "late": late,
        "omitted": min(rows[P]["duties"]),
        "manifest": blob(manifest["manifest_pin"]),
        "voteCounts": [len(f[5]) for f in suffix],
    }
