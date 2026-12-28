"""Size-specific sealed inputs for the staged SHV2 relay, with a Trial 05 control."""

import json
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import _unique, array, blob, check, parse
from research.thousand_input import source as reference
from research.thousand_input.frame import A, E, H, T, assignment
from tools.r19.shs_frames import prior

PROFILES = {
    2000: "0x967ad20e64ed9edfb2288625ab5c280207d2b5aba9975897c011dcd3f9d24021",
    4096: "0x06cb3e44f01b2a5a91aaa59d4a3d967c98ebcc85476c42d1d089c3c63eca6fa3",
}


def pins(size):
    check(type(size) is int and size in (1000, 2000, 4096), "unsupported population")
    if size == 1000:
        return {
            "trial": 5,
            "last": 320,
            "manifest": "0x" + reference.MANIFEST.hex(),
            "weight": 254_872_500,
            "suffix": reference.SUFFIX,
            "raw": reference.PACKED,
            "profile": "0xef3d88992ae5ff62af3b3c6535e800b7efdf7447d116c33dc256d6c212f58f2c",
            "report": "ee33e859d38d89511f844f19266d143956f858bb41a7ace919f5cbb99c4e2c6d",
        }
    path = Path(__file__).with_name(f"pins-{size}.json")
    check(path.is_file(), "unsealed population")
    pin = parse(path.read_bytes())
    check(
        pin["trial"] == {2000: 6, 4096: 7}[size] and pin["last"] in (320, 328),
        "wrong trial",
    )
    check(pin["raw"].keys() == reference.PACKED.keys(), "incomplete signed archive")
    return pin | {"profile": PROFILES[size]}


def predecessor(archive, size, pin):
    if size == 1000:
        return reference.predecessor(archive)
    from research.many_prefix import package as prefix
    from research.many_prefix.source import fixed, profile, read

    settings = profile(size)
    check(
        settings.trial == pin["trial"]
        and keccak(fixed(archive / "profile.json", size)) == blob(pin["profile"]),
        "different predecessor",
    )
    start, _, incoming, bls = prefix(archive, size)
    # This auxiliary projection is separate from the grouped BLS frame reader.
    fixed(archive / "old-participation.json", size)
    manifest = read(archive / "manifest.json", size)
    hand = read(archive / "handover.json", size)
    check(
        blob(manifest["manifest_pin"])
        == blob(pin["manifest"])
        == blob(hand["manifestPin"])
        and manifest["trial_id"] == settings.trial
        and manifest["wire_version"] == 1
        and manifest["synthetic"] is True
        and blob(manifest["config"]["pin"]) == settings.config
        and blob(manifest["parent"]) == settings.head
        and sum(e[6] for e in incoming) == pin["weight"]
        and blob(manifest["grant"]["roster_root"]) == bls[A - 1][1][12],
        "different cutover",
    )
    selected = hand["targets"]["33"]
    state = prior(bls, A, selected)
    args = assignment(manifest, incoming, size)
    previous = blob(read(archive / "states.json", size)[-1]["randaoMix"])
    return (
        start,
        incoming,
        bls,
        manifest,
        state,
        args,
        previous,
        {A: blob(selected), 287: settings.head},
    )


def read_suffix(path, expected):
    """Check before JSON parsing and release the byte buffer before expanding records."""
    check(path.stat().st_size <= 192_000_000, "oversized suffix")
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == expected, "different signed suffix")
    text = raw.decode("utf-8")
    del raw
    return json.loads(text, object_pairs_hook=_unique)


def signed(archive, size, pin):
    export = read_suffix(archive / "suffix.json", pin["suffix"])
    count = pin["last"] - 287
    votes = (count - 1) * (size // 8) - 1
    check(
        export["synthetic"] is True
        and export["voteFormat"] == "SHV2"
        and export["format"] == "native-shs-subset-v1"
        and export["manifest_pin"] == pin["manifest"]
        and export["prefix_pin"] == pin["profile"]
        and (export["first_slot"], export["last_slot"], export["nic_checked"])
        == (288, pin["last"], count)
        and (export["votes"], export["signed"]) == (votes, votes + 2 * count)
        and (export["W"], export["X"], export["F"])
        == (pin["weight"], pin["weight"], 0),
        "different signed projection",
    )
    blocks = array(export["blocks"], count, count)
    for name, digest in pin["raw"].items():
        with (archive / name).open("rb") as stream:
            reference.compare_stream(
                stream, reference.projections(blocks, name), digest
            )
    for row in blocks:
        body = blob(row["body"], None)
        check(
            4 + 468 + len(body)
            == row["nativeEnvelopeBytes"]
            <= row["nativeLimit"]
            == 16384,
            "different native envelope",
        )
    return export


def compare(export, data, incoming):
    """Compare separately reported aggregate counts to actual masks, duties and openings."""
    voters = [v for f in data["frames"][1:] for v in f[5]]
    check(
        export["T_indices"] == voters
        and export["T_weight"] == data["weights"][37]
        and export["absent"]
        == {
            "index": data["omitted"],
            "epoch": 38,
            "slot": 311,
            "still_justified": True,
        },
        "different terminal voters",
    )
    for name, slot in (("E", E), ("T", T)):
        check(
            export[name]
            == {
                "slot": slot,
                "epoch": slot // 8,
                "root": "0x" + data["roots"][slot].hex(),
            },
            "different selected root",
        )
    for slot, early in zip((T, H), export["early"], strict=True):
        epoch = slot // 8 - 1
        assigned = export["blocks"][slot - 1 - 288]["duties"]
        timely, late = data["weights"][epoch], data["late"][slot]
        check(
            early
            == {
                "alreadyCounted": timely,
                "arrivedLate": late,
                "assignedAtPrior": assigned,
                "boundarySlot": slot,
                "currentAfter": 0,
                "epoch": epoch,
                "finalSlotWeight": sum(incoming[i][-1] for i in assigned),
                "includedThroughSlot": slot - 1,
                "previousAfter": timely + late,
            },
            "different reported boundary weights",
        )


def package(archive, size):
    """Return the closed staged witness. No external file can select a different pin."""
    archive = Path(archive)
    pin = pins(size)
    export = signed(archive, size, pin)
    before = predecessor(archive, size, pin)
    data = reference.reconstruct(export["blocks"], before)
    compare(export, data, before[1])
    return dict(data, seats=size)
