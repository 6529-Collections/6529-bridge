"""Importer for the sealed, synthetic first-day roster experiment. No live sources."""

from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import blob, check, num, parse
from tools.r19 import native_relay as wire
from tools.r19.shs_frames import unpack

from .replay import describe
from .source import bootstrap, package

CLOSED = "32dd411d27b35b8e1f539277ee7063a6d4ff53b83cf27282efb8f69bab860d02"
PROFILE = "0d694a397ba0714299dd5d63d0bff533a8c33283ff930d413c839ef4c79596e5"
BLOCKS = "9fd707f07e142eef53ba79c3e2f892d6cf196e3f27bbbf6aacf43a1409c0cd69"
PIN = bytes.fromhex("5380bcceb38b9afd9d8fc7c268cbe816838aa0c3729e59b1b07583b97bc71620")


def load(directory):
    directory = Path(directory)
    manifest = (directory / "CLOSED.json").read_bytes()
    check(sha256(manifest).hexdigest() == CLOSED, "different sealed manifest")
    hashes = parse(manifest)["sha256"]
    check(
        len(hashes) == 414
        and hashes["profile.json"] == PROFILE
        and hashes["history/blocks.bin"] == BLOCKS,
        "wrong sealed history",
    )
    files = {}
    for name, expected in hashes.items():
        files[name] = (directory / name).read_bytes()
        check(sha256(files[name]).hexdigest() == expected, "different input " + name)
    profile = parse(files["profile.json"])
    clock, pin, initial = bootstrap(directory / "profile.json", PROFILE, 18)
    check(
        initial == wire.start(profile)
        and pin == PIN
        and hashes["genesis/release-schedule"] == initial[3].hex(),
        "wrong bootstrap",
    )
    states = parse(files["history/states.json"])
    check(
        len(states) == 329 and blob(states[0]["root"]) == initial[2],
        "wrong state range",
    )
    rosters = parse(files["history/rosters.json"])
    check(
        [x["day"] for x in rosters] == [20746, 20747]
        and rosters[0]["entries"] == profile["firstRoster"]["entries"],
        "different roster days or genesis list",
    )
    archive = files["history/blocks.bin"]
    signed = []
    cursor = 0
    for height, row in enumerate(states):
        state = wire.state(row["state"])
        check(
            row["height"] == row["slot"] == height
            and state == unpack(blob(row["stateCE"], 420))
            and keccak(blob(row["state"], 576)) == blob(row["stateRoot"]),
            "wrong native state",
        )
        if not height:
            check(initial[-1] == state, "wrong genesis")
            continue
        size = num(archive[cursor : cursor + 4])
        data = archive[cursor + 4 : cursor + 4 + size]
        cursor += size + 4
        check(
            len(data) == size
            and data == files[f"history/block-{height}.ce"]
            and row["hasUserTransactions"] is False,
            "different signed block",
        )
        item = (data, state, ())
        slot, block = describe(item)[:2]
        check(
            slot == height and block == blob(row["root"]), "different block commitment"
        )
        signed.append(item)
    check(cursor == len(archive), "trailing data")
    lists, frames = package(clock, initial, rosters, signed)
    openings = {}
    for name, data in files.items():
        if not name.startswith("history/open-"):
            continue
        slot = int(name.removeprefix("history/open-").removesuffix(".json"))
        prefix = (
            bytes.fromhex("411400010001")
            + blob(states[slot]["fieldsHash"])
            + blob(states[slot]["stateCE"], 420)
        )
        openings[slot] = {}
        for key, entry in parse(data).items():
            proof = blob(entry["proof"], None, limit=16384)
            check(proof.startswith(prefix), "opening under different header")
            openings[slot][key] = proof
    return clock, pin, initial, lists, frames, openings
