"""Pinned two-day reweighting trial. The EVM reader verifies signatures and finality separately."""

from pathlib import Path

from reader.codec import blob, check, num, parse

from . import signed

PROFILE = "f0ca74985e10582e6035bd27be0cab557d9ad45b1a4499714dadd4d359b5bb41"
PIN = bytes.fromhex("863becef94e0e8b0c071e93dfdbb8286001661d497bed28dc1e7522b9138f51a")
CLOSED = "a4490b6246bab14abf125a3b49653f687296a67ff9d59ac65e9d40261df2c870"
BLOCKS = "b3aafc6fa98fb6b6e978835ff3c995af0d8e8111e7a143b26b05e246991472f7"

# Digests captured before voting, independent of the sealed package.
GENESIS = {
    "identities": "5035775589b8b43dd33ac34e1dde49b8f10f26639c0154af981686929e2253ed",
    "network-id": "b672e2a92cdb37fbd71bb29681367a0efed852e32e15e94ad4c50c7aeb96ecac",
    "release-schedule": "d26c898fe55d868b7faa5095debb7f101b52da3d3edde7751c5887a1f69b250e",
    "roster": "e5efa40338f19990fda412f7eb2a10e366b5b4ba9673fd70d79e42301e9f96fd",
    "schedule": "cc6002011cb9d1382c93d9015ef5958aa05b9be8faca80ab56b5d13d06ca0c87",
}


def _profile(directory):
    for name, digest in GENESIS.items():
        signed._read(directory, "genesis/" + name, digest)
    profile = parse(signed._read(directory, "profile.json", PROFILE))
    day = profile["syntheticDay"]
    item = blob(day["systemItem"], None)
    check(
        profile["fixture"] is True
        and profile["actionIssued"] is False
        and profile["trialFamily"] == "0x0c29"
        and profile["trialSchema"] == 2
        and (
            day["slot"],
            profile["fixSlot"],
            profile["activationSlot"],
            profile["lastSlot"],
        )
        == (240, 264, 288, 344)
        and item[:6] == bytes.fromhex("00010000510a"),
        "different trial scope",
    )
    weights = {
        blob(row["wallet"], 20).rjust(32, b"\x00"): row["tdh"] for row in day["wallets"]
    }
    check(
        len(weights) == 6 and sum(weights.values()) == 135000, "different daily weights"
    )
    return item, weights


def _system(frames):
    """Collect SYSTEM items from the already validated, body-root-bound CE."""
    result = []
    for height, frame in enumerate(frames, 1):
        data = frame[0]
        body = data[422 + 25 * num(data[322:326]) :]
        cursor = 8
        for _ in range(num(body[4:8])):
            section, count = (
                num(body[cursor : cursor + 2]),
                num(body[cursor + 2 : cursor + 6]),
            )
            check(section != 6 and not frame[-1], "unexpected user transaction")
            cursor += 6
            for _ in range(count):
                size = num(body[cursor : cursor + 4])
                cursor += 4
                if section == 2:
                    result.append((height, body[cursor : cursor + size]))
                cursor += size
        check(cursor == len(body), "invalid section boundary")
    return result


def load(directory):
    """Return the same six fields as day1.load, with unchanged StateProof bytes."""
    directory = Path(directory).resolve(strict=True)
    item, weights = _profile(directory)
    source = signed.load(directory, PROFILE, CLOSED, BLOCKS, PIN)
    clock, _, _, lists, frames, openings = source
    check(
        len(frames) == 344 and _system(frames) == [(240, item)],
        "different system operation",
    )
    old, new = lists[clock.first_day], lists[clock.first_day + 1]
    check(
        len(old) == len(new) == 6
        and len({entry[0] for entry in new}) == 6
        and sum(entry[-1] for entry in old) == 106500,
        "different roster size or starting weights",
    )
    for before, after in zip(old, new):
        check(
            before[:6] == after[:6]
            and after[1]
            and not after[2]
            and before[-1] != after[-1] == weights[after[0]],
            "different daily membership or weight",
        )
    # Check the expected record envelope only. The separate handover consumer
    # validates this proof and the full plan under the accepted checkpoint.
    proof = openings[264]["0x0c290000510b"]
    check(
        proof[509:518] == bytes.fromhex("01000000d30c290002"),
        "different trial handover record",
    )
    return source
