"""Read one pinned synthetic archive. Native signature and state proof verification follow separately.

Opening values are opaque here. Their envelope, state and key must match the
export. No record version is converted or granted authority by the importer.
"""

from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import h
from reader.codec import blob, check, num, parse, u, uint
from tools.r19 import native_relay as wire
from tools.r19.shs_frames import unpack

from .replay import describe
from .source import bootstrap, package


def _pin(value):
    if isinstance(value, str):
        value = blob("0x" + value.removeprefix("0x"))
    check(
        type(value) is bytes and len(value) == 32 and any(value),
        "missing or invalid digest",
    )
    return value


def _read(directory, name, expected):
    path = (directory / name).resolve(strict=True)
    check(path.is_relative_to(directory) and path.is_file(), "nonlocal archive member")
    data = path.read_bytes()
    check(sha256(data).digest() == _pin(expected), "different bytes for " + name)
    return data


def _members(directory, profile, closed, blocks):
    hashes = parse(_read(directory, "CLOSED.json", closed))["sha256"]
    check(
        hashes["profile.json"] == profile.hex()
        and hashes["history/blocks.bin"] == blocks.hex(),
        "wrong profile or signed archive",
    )
    required = {
        "profile.json",
        "genesis/identities",
        "genesis/network-id",
        "genesis/release-schedule",
        "genesis/roster",
        "genesis/schedule",
        "history/blocks.bin",
        "history/states.json",
        "history/rosters.json",
        "history/finalizations.json",
    }
    check(required <= hashes.keys(), "missing archive member")
    states = parse(
        _read(directory, "history/states.json", hashes["history/states.json"])
    )
    last = len(states) - 1
    check(last in (328, 344), "unsupported sealed height")
    required.update(f"history/block-{i}.ce" for i in range(1, last + 1))
    allowed = required | {f"history/open-{i}.json" for i in range(last + 1)}
    if last == 344:
        allowed.add("CONTINUATION.json")
    check(
        required <= hashes.keys() <= allowed, "incomplete or unexpected archive layout"
    )
    files = {
        name: _read(directory, name, digest)
        for name, digest in hashes.items()
        if name != "history/states.json"
    }
    return states, files


def _continuation(plan, profile, parent, prefix):
    # The caller pins the full continuation. A declaration alone cannot prove
    # that another archive used the same old records or was signed earlier.
    check(
        plan["profileSHA256"] == profile.hex()
        and plan["existingBlocksSHA256"] == sha256(prefix).hexdigest()
        and plan["first"] == 329
        and plan["last"] == 344
        and plan["priorBlockRoot"] == parent
        and plan["nativeSchedule"] == "unchanged"
        and uint(plan["newApplicationTransactions"]) == 0,
        "different continuation prefix",
    )


def _openings(data, row):
    prefix = (
        bytes.fromhex("411400010001")
        + blob(row["fieldsHash"])
        + blob(row["stateCE"], 420)
    )
    result = {}
    for key, entry in parse(data).items():
        name = blob(key, None, limit=128)
        proof = blob(entry["proof"], None, limit=16384)
        check(
            len(name) >= 2
            and len(proof) >= 544 + len(name)
            and proof.startswith(prefix)
            and proof[458] == (2 if name[0] == 12 else 1)
            and proof[499:503] == u(len(name), 4)
            and proof[503 : 503 + len(name)] == name,
            "wrong opening envelope",
        )
        value = entry["value"]
        raw = b"" if value is None else blob(value, None, limit=16384)
        expected = b"\x00" if value is None else b"\x01" + u(len(raw), 4) + raw
        check(
            len(proof) >= 543 + len(name) + len(expected)
            and proof.startswith(expected, 503 + len(name)),
            "different opening value",
        )
        result[key] = proof
    return result


def load(directory, profile_sha256, closed_sha256, blocks_sha256, bootstrap_pin):
    """Return clock, pin, initial, lists, frames and openings, as in day1.load.

    Each digest is 32 bytes or lowercase hex, optionally prefixed by 0x.
    Use the pinned CLOSED and blocks digests for the entire folder being read.
    Only the two-day, gapless, transaction-free test grid is supported.
    """
    directory = Path(directory).resolve(strict=True)
    profile_hash, closed, blocks, expected = map(
        _pin, (profile_sha256, closed_sha256, blocks_sha256, bootstrap_pin)
    )
    states, files = _members(directory, profile_hash, closed, blocks)
    profile = parse(files["profile.json"])
    clock, pin, initial = bootstrap(directory / "profile.json", profile_hash.hex(), 18)
    check(
        pin == expected
        and initial == wire.start(profile)
        and sha256(files["genesis/release-schedule"]).digest() == initial[3],
        "wrong bootstrap",
    )
    rosters = parse(files["history/rosters.json"])
    check(
        [r["day"] for r in rosters] == [clock.first_day, clock.first_day + 1]
        and rosters[0]["entries"] == profile["firstRoster"]["entries"],
        "different roster grid or genesis list",
    )
    roots = [blob(r["root"]) for r in rosters]
    archive = files["history/blocks.bin"]
    signed, openings = [], {}
    cursor = 0
    for height, row in enumerate(states):
        state = wire.state(row["state"])
        root = blob(row["root"])
        check(
            uint(row["height"]) == uint(row["slot"]) == height
            and uint(row["epoch"]) == height // 8
            and state == unpack(blob(row["stateCE"], 420))
            and keccak(blob(row["state"], 576)) == blob(row["stateRoot"])
            and h("BlockRoot.v1", 1, blob(row["stateRoot"]), blob(row["fieldsHash"]))
            == root,
            "different state or header",
        )
        next_list = (
            (roots[1], clock.slots)
            if wire.FIX_MS // clock.slot_ms <= height < clock.slots
            else (bytes(32), 0)
        )
        check(
            state[11] == roots[height // clock.slots] and state[12:14] == next_list,
            "different roster commitment",
        )
        name = f"history/open-{height}.json"
        if name in files:
            openings[height] = _openings(files[name], row)
        if not height:
            check(initial[2] == root and initial[-1] == state, "wrong genesis")
            continue
        size = num(archive[cursor : cursor + 4])
        data = archive[cursor + 4 : cursor + 4 + size]
        cursor += size + 4
        check(
            422 <= size == len(data)
            and data == files[f"history/block-{height}.ce"]
            and row["hasUserTransactions"] is False
            and uint(row["ruleVersion"]) == state[1],
            "different signed block",
        )
        check(
            describe((data, state))[:2] == (height, root), "different block commitment"
        )
        signed.append((data, state, ()))
        if height == 328 and "CONTINUATION.json" in files:
            _continuation(
                parse(files["CONTINUATION.json"]),
                profile_hash,
                row["root"],
                archive[:cursor],
            )
    check(cursor == len(archive), "trailing signed data")
    lists, frames = package(clock, initial, rosters, signed)
    return clock, pin, initial, lists, frames, openings
