"""Read only the pinned old BLS branch. No post-activation frame is an input."""

from hashlib import sha256

from eth_hash.auto import keccak

from finality.codec import h, hx
from reader.codec import blob, check, num, parse, u
from research.seats_prefix.source import ANCHOR, CONFIG, HEAD, fixed, package
from tools.r19.shs_register import record, registration

from .build import calendar

COMPANION = "23c308a89c87f633af935c43cc4cd588f926af996e2f6c3b05d28dafffe84900"


def committee(network, epoch, mix):
    """One group per slot, shuffled from the exact epoch-minus-two mix."""
    seed = h("ChainCommittees.v1", network, epoch, mix)
    perm = list(range(64))
    for m in range(63):
        i = 63 - m
        word = h("ChainShuffle.v1", seed, m // 4)
        offset = m % 4 * 8
        j = num(word[offset : offset + 8]) % (i + 1)
        perm[i], perm[j] = perm[j], perm[i]
    return [perm[i : i + 8] for i in range(0, 64, 8)]


def binding(path, directory, states, frames):
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == COMPANION, "wrong h279 companion")
    doc = parse(raw)
    scope = doc["source"]
    check(
        doc["synthetic"] is True
        and doc["seats"] == 64
        and doc["finalizedSlot264At"] == 280
        and doc["replayedThrough"] == 287
        and blob(doc["profileKeccak"]) == keccak(fixed(directory / "profile.json"))
        and blob(doc["prefixKeccak"]) == keccak(fixed(directory / "blocks.bin"))
        and scope["height"] == scope["slot"] == 279
        and scope["blockRoot"]
        == states[279]["root"]
        == "0x01f07d44cd94fb8869c8a3c208be82cc28a16b4083301cde1678b724722bdacd"
        and scope["fieldsHash"] == states[279]["fieldsHash"]
        and scope["stateCE"] == states[279]["stateCE"],
        "different predecessor",
    )
    paths = {}
    parent, _, _ = record(frames, states, 279)
    wanted = ((17, 32), (17, 33), (17, 34), (24, 33), (24, 34))
    for row, (tag, epoch) in zip(scope["openings"], wanted, strict=True):
        family = bytes((12, tag))
        key = family + u(epoch)
        value = (
            states[epoch * 8 + 7]["randaoMix"]
            if tag == 17
            else states[epoch * 8]["root"]
        )
        proof = blob(row["stateProof"], None)
        check(
            row["member"] is True
            and row["epoch"] == epoch
            and row["kind"] == ("mix" if tag == 17 else "checkpoint")
            and row["decoded"] == value
            and blob(row["key"], 10) == key
            and blob(row["value"], 36) == family + u(1, 2) + blob(value)
            and parent.value(key, proof) == blob(value),
            "different parent opening",
        )
        paths[hx(key)] = proof
    return paths


def trace_paths(directory, frames, states, old):
    trace = parse(fixed(directory / "old-participation.json"))
    check(
        [r["slot"] for r in trace] == list(range(263, 288)), "old participation range"
    )
    network = frames[0][1][0]
    duties = {
        e: committee(network, e, blob(states[(e - 2) * 8 + 7]["randaoMix"]))
        for e in (33, 34, 35)
    }
    paths = {}
    for row in trace[16:]:
        slot = row["slot"]
        snap, _, _ = record(frames, states, slot)
        paths[slot] = p = {"0x0c1a": blob(row["finalityProof"], None)}
        final = snap.value(bytes.fromhex("0c1a"), p["0x0c1a"])
        check(len(final) == 145, "FFG size")
        for i, item in enumerate(row["participation"]):
            epoch = slot // 8 - 1 + i
            n = min(8, slot - 8 * epoch)
            bits = sum(1 << j for group in duties[epoch][:n] for j in group)
            weight = sum(r[6] for j, r in enumerate(old) if (bits >> j) & 1)
            key = bytes.fromhex("0c19") + u(epoch)
            check(
                item["epoch"] == epoch
                and blob(item["key"], 10) == key
                and item["weight"] == weight == num(final[121 + 8 * i : 129 + 8 * i])
                and item["bitmap"]
                == (hx(bits.to_bytes(8, "little")) if bits else "0x"),
                "previous or current duty mismatch",
            )
            if bits:
                proof = blob(item["opening"], None)
                check(
                    snap.value(key, proof) == u(8, 4) + bits.to_bytes(8, "little"),
                    "native participation",
                )
                p[hx(key)] = proof
            else:
                check(item["value"] is None, "unexpected initial credit")
        check(len(row["participation"]) == 2, "participation shape")
    before = trace[16]["participation"][1]
    after = trace[-1]["participation"][1]
    check(
        (before["bitmap"], before["weight"]) == ("0xefbbbfddffffff7b", 1842500)
        and (after["bitmap"], after["weight"]) == ("0xfffdfbee6fff7ffd", 1784500),
        "changed grouped votes",
    )
    return paths


def load(directory, companion):
    initial, old, incoming, frames = package(directory)
    states, hand, manifest = [
        parse(fixed(directory / (name + ".json")))
        for name in ("states", "handover", "manifest")
    ]
    check(
        blob(hand["last"]["root"]) == blob(manifest["parent"]) == HEAD
        and hand["manifestPin"] == manifest["manifest_pin"]
        and blob(manifest["config"]["pin"]) == CONFIG,
        "different activation",
    )
    registration(frames, states, hand, manifest)
    rec, _, _ = record(frames, states, 264)
    auth = blob(hand["authorization"]["nextRosterProof"], None)
    check(
        rec.value(bytes.fromhex("0c17") + u(20747, 4), auth)
        == fixed(directory / "roster-20747.ce")[4:]
        and blob(manifest["grant"]["roster_root"]) == frames[263][1][12]
        and frames[263][1][13] == 288,
        "different next list",
    )
    paths = trace_paths(directory, frames, states, old)
    paths[279].update(binding(companion, directory, states, frames))
    return (
        calendar(ANCHOR),
        ANCHOR,
        initial,
        {20746: old, 20747: incoming},
        frames,
        paths,
    )
