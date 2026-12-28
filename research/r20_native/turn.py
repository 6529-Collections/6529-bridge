"""Closed, synthetic 22-day roster trial. Native execution chooses the roster.

The recorded duty lists are inputs to the full signed relay. The daily
wallet comparison is a separate check of this fixture's expected outcome.
"""

from pathlib import Path

from eth_abi import decode

from reader.codec import blob, check, parse, u, uint

from . import action, replay, signed
from .source import bootstrap, package

PROFILE = "c498523a3f2a801a5db83f838eb9968e19e28bace33edabfc9d7ab3a367d0d55"
PIN = bytes.fromhex("d83dbc85eb098bc1ac2d2a28aaa8c63c4f439842f88c067bc59eef2f022568a5")
GENESIS = {
    "identities": "5035775589b8b43dd33ac34e1dde49b8f10f26639c0154af981686929e2253ed",
    "network-id": "f92d1a2cd8d92e673d4feb380ac14f833a5eeaea059b7228a33711c457c6987f",
    "release-schedule": "edf1001a06f234f2a3f04888e4e5202a6019ddbeccaab3d521d458224dc7a529",
    "roster": "4d0316a0f1bf03bb9062eeb63fb60b3be0790d538882e5d039523752c36051b7",
    "schedule": "cc6002011cb9d1382c93d9015ef5958aa05b9be8faca80ab56b5d13d06ca0c87",
}


def preflight(directory, profile_sha256=PROFILE, bootstrap_pin=PIN):
    """Read only the original profile and genesis inputs."""
    directory = Path(directory).resolve(strict=True)
    digest = signed._pin(profile_sha256)
    check(digest.hex() == PROFILE, "wrong trial profile")
    profile = parse(signed._read(directory, "profile.json", PROFILE))
    for name, expected in GENESIS.items():
        signed._read(directory, "genesis/" + name, expected)
    clock, pin, initial = bootstrap(directory / "profile.json", PROFILE, 22)
    check(
        signed._pin(bootstrap_pin) == pin == PIN
        and initial[3].hex() == GENESIS["release-schedule"],
        "wrong trial bootstrap",
    )
    check(
        profile["fixture"] is True
        and profile["actionIssued"] is False
        and "actionPlan" not in profile
        and profile["trialSchema"] == 2
        and profile["trialFamily"] == "0x0c29"
        and profile["day"] == clock.first_day
        and profile["slotsPerDay"] == clock.slots == 288
        and clock.changes == tuple((v, (v - 1) * clock.slots) for v in range(1, 21))
        and (
            profile["activation20"],
            profile["fixSlot"],
            profile["activationSlot"],
            profile["lastSlot"],
        )
        == (5472, 5736, 5760, 6096),
        "unsupported trial calendar",
    )
    check(len(profile["syntheticDays"]) == clock.days, "wrong daily sequence")
    for i, day in enumerate(profile["syntheticDays"]):
        check(
            day["day"] == clock.first_day + i
            and day["slot"] == 240 + i * clock.slots
            and blob(day["systemItem"], None).startswith(
                b"\x00\x01" + u(day["day"], 4)
            ),
            "wrong daily input",
        )
    return clock, pin, initial


def load(directory, profile_sha256, closed_sha256, blocks_sha256, bootstrap_pin):
    """Return clock, pin, initial, lists, frames, openings for Walk or full replay."""
    directory = Path(directory).resolve(strict=True)
    clock, pin, initial = preflight(directory, profile_sha256, bootstrap_pin)
    hashes = parse(signed._read(directory, "CLOSED.json", closed_sha256))["sha256"]
    check(
        hashes["profile.json"] == PROFILE
        and hashes["history/blocks.bin"] == signed._pin(blocks_sha256).hex()
        and all(hashes["genesis/" + name] == value for name, value in GENESIS.items()),
        "manifest does not bind expected inputs",
    )
    pending = set(hashes)

    def member(name):
        pending.remove(name)
        return signed._read(directory, name, hashes[name])

    profile = parse(member("profile.json"))
    for name in GENESIS:
        member("genesis/" + name)
    states = action._state_rows(member("history/states.json"), profile["lastSlot"])
    rosters = parse(member("history/rosters.json"))
    finalizations = parse(member("history/finalizations.json"))
    transactions = "history/transactions.json"
    if transactions in hashes:
        check(parse(member(transactions)) == [], "unexpected transaction metadata")
    blocks = action._raw_blocks(
        member("history/blocks.bin"),
        states,
        clock,
        initial,
        rosters,
        profile,
        {},
        member,
        hashes,
    )
    openings = {}
    for row in states:
        slot = row["slot"]
        name = f"history/open-{slot}.json"
        if name in hashes:
            openings[slot] = signed._openings(member(name), row)
    check(not pending, "unconsumed archive member")
    lists, frames = package(clock, initial, rosters, blocks)
    return (
        clock,
        pin,
        initial,
        lists,
        action.Frames(frames, finalizations, []),
        openings,
    )


def install(lab, source, *, stops=(), batch=8):
    """Verify all signed blocks, compare the native record and check each old authorization."""
    clock, pin, initial, lists, frames, openings = source
    check(
        pin == PIN and isinstance(frames, action.Frames) and not frames.transactions,
        "wrong roster trial",
    )
    result = replay.install(
        lab, clock, pin, initial, lists, frames, stops=stops, batch=batch
    )
    observed = result["observations"]
    check(
        list(observed) == [r["epoch"] for r in frames.finalizations],
        "different recorded epochs",
    )
    verified, by_root = [], {}
    for row in frames.finalizations:
        obs = observed[uint(row["epoch"])]
        slot, root = uint(row["at"]), blob(row["root"])
        check(
            obs[0][1] == root and obs[1] == obs[2] == slot and root not in by_root,
            "different observation",
        )
        by_root[root] = obs
        proof = openings.get(slot, {}).get("0x0c1a")
        if proof is not None:
            (ok,) = decode(
                ["bool"], lab.call(replay.NAME, "verifyRealization", obs, proof)
            )
            check(ok, "wrong finality proof")
            verified.append(slot)
    authorities = result["authorizations"]
    check(list(authorities) == list(lists)[1:], "missing authorization")
    for day, (old, realized, slot, height) in authorities.items():
        activation = (day - clock.first_day) * clock.slots
        obs = by_root[old]
        check(
            obs[0][10] == realized
            and obs[3] == obs[0][9]
            and obs[1] == slot < activation
            and result["heads"][height][:2] == (slot, realized),
            "unsupported switch",
        )
    result["verifiedRealizations"] = verified
    return result
