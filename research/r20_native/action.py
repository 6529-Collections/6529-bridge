"""Offline import of one independently pinned, multi-day signed execution archive.

The import checks bytes, commitments and schedule coverage. Only the full
reader can publish a finalized observation. Transaction commitments alone
say nothing about successful execution, charges or authorization to deliver.
"""

import json
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h
from finality.codec import root as list_root
from reader.codec import blob, check, num, parse, u, uint
from tools.r19 import native_relay as wire
from tools.r19.shs_frames import unpack

from . import replay, signed
from .source import bootstrap, package

PROFILE = "3045bb81f9bb9db110156b6f875d477fa5f8a97af3d8a91282ffc892f5f79f1a"
PIN = bytes.fromhex("425fef9821de7683c09be22acdb0483f43a83a29eeb16c3ddf32984aa45dd90a")
GENESIS = {
    "identities": "5035775589b8b43dd33ac34e1dde49b8f10f26639c0154af981686929e2253ed",
    "network-id": "f92d1a2cd8d92e673d4feb380ac14f833a5eeaea059b7228a33711c457c6987f",
    "release-schedule": "edf1001a06f234f2a3f04888e4e5202a6019ddbeccaab3d521d458224dc7a529",
    "roster": "b61770567b2d89973d9e25eec4aea641495081a2cb5a65928d26f684f9b27f79",
    "schedule": "cc6002011cb9d1382c93d9015ef5958aa05b9be8faca80ab56b5d13d06ca0c87",
}
OPERATIONS = (
    ("propose", 0x0108),
    ("approve", 0x0109),
    ("execute", 0x010C),
    ("repeat", 0x010C),
)


def preflight(directory, profile_sha256=PROFILE, bootstrap_pin=PIN):
    """Check the pre-vote public files and return clock, pin and initial ABI."""
    directory = Path(directory).resolve(strict=True)
    digest = signed._pin(profile_sha256)
    profile = parse(signed._read(directory, "profile.json", digest))
    for name, expected in GENESIS.items():
        signed._read(directory, "genesis/" + name, expected)
    last = uint(profile["lastSlot"])
    days = last // uint(profile["slotsPerDay"]) + 1
    clock, pin, initial = bootstrap(directory / "profile.json", digest.hex(), days)
    check(
        digest.hex() == PROFILE and signed._pin(bootstrap_pin) == pin == PIN,
        "different trial or anchor",
    )
    check(
        profile["fixture"] is True
        and profile["trialSchema"] == 2
        and profile["trialFamily"] == "0x0c29"
        and profile["day"] == clock.first_day
        and profile["slotsPerDay"] == clock.slots
        and clock.changes == tuple((v, (v - 1) * clock.slots) for v in range(1, 21))
        and clock.changes[-1][1] == profile["activation20"]
        and profile["activationSlot"] % clock.slots == 0
        and profile["fixSlot"]
        == profile["activationSlot"] - clock.slots + wire.FIX_MS // clock.slot_ms,
        "unsupported calendar",
    )
    plan = profile["actionPlan"]
    slots = [uint(plan[name]) for name, _ in OPERATIONS]
    check(
        slots == sorted(set(slots))
        and profile["activationSlot"] <= slots[0] < slots[-1] <= last
        and blob(plan["source"]) == initial[-1][0]
        and plan["rule"] == 20
        and plan["destinationChainId"] == 31337
        and plan["authority"] == "NETWORK"
        and plan["opClass"] == "0x0d20"
        and all(slot % 8 == 0 and slot + 23 <= last for slot in plan["at"]),
        "unsupported action plan",
    )
    check(len(profile["syntheticDays"]) == days, "different synthetic day count")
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


def _unique(items):
    fields = dict(items)
    check(len(items) == len(fields), "duplicate export field")
    return fields


def _state_rows(data, last):
    """The full contiguous state array exceeds the generic small-fixture limit."""
    check(len(data) <= (last + 1) * 8192, "oversize state export")
    rows = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    check(
        type(rows) is list and 1 < len(rows) <= last + 1 and rows[-1]["slot"] == last,
        "wrong state extent",
    )
    return rows


def _sections(data):
    """Collect application and system CE independently of the supplied row labels."""
    body = data[422 + 25 * num(data[322:326]) :]
    check(
        body[:4] == bytes.fromhex("41020001") and 1 <= num(body[4:8]) <= 6,
        "wrong body schema",
    )
    pos, system, transactions = 8, [], []
    for _ in range(num(body[4:8])):
        tag, count = num(body[pos : pos + 2]), num(body[pos + 2 : pos + 6])
        pos += 6
        check(0 < count <= (len(body) - pos) // 4, "invalid section count")
        for _ in range(count):
            size = num(body[pos : pos + 4])
            pos += 4
            check(0 < size <= len(body) - pos, "invalid section item")
            if tag == 2:
                system.append(body[pos : pos + size])
            if tag == 6:
                transactions.append(body[pos : pos + size])
            pos += size
    check(pos == len(body), "trailing section data")
    return system, transactions


def _receipt(row, raw, txid, sigs):
    """Check the native result and fee bytes without interpreting execution as delivery."""
    paid = row["feePaid"]
    check(
        type(paid) is str
        and 1 <= len(paid) <= 39
        and paid.isascii()
        and paid.isdigit()
        and str(int(paid)) == paid,
        "noncanonical fee",
    )
    fee, work = uint(int(paid), 128), uint(row["ruUsed"])
    code, detail = uint(row["code"], 16), uint(row["detail"], 32)
    check(
        0 < fee <= num(raw[137:153]) and 0 < work <= num(raw[153:161]),
        "outside signed fee or work limit",
    )
    ce = txid + u(code, 2) + u(detail, 4) + u(fee, 16) + u(work)
    result = h("TxResult.v1", txid, code, detail, fee, work)
    results = list_root("TxResults.v1", [result])
    check(
        blob(row["resultCE"], 62) == ce
        and blob(row["resultLeaf"]) == result
        and blob(row["resultsRoot"]) == results
        and row["resultSiblings"] == [],
        "wrong result opening",
    )
    tx = h("TxLeaf.v1", txid, keccak(sigs))
    check(
        uint(row["index"], 32) == 0
        and blob(row["signaturesHash"]) == keccak(sigs)
        and blob(row["txLeaf"]) == tx
        and blob(row["txSectionRoot"]) == list_root("BodySection.v1", [tx])
        and row["txSiblings"] == [],
        "different TXS opening",
    )
    return results


def _transactions(profile, rows):
    """Return exact per-slot CE and the hints needed to recompute TXS leaves."""
    plan = profile["actionPlan"]
    check(len(rows) == len(OPERATIONS), "wrong action sequence")
    result = {}
    for (name, operation), row in zip(OPERATIONS, rows):
        slot = uint(plan[name])
        raw = blob(row["signedCE"], None, limit=65536)
        txid, sigs = blob(row["txId"]), blob(row["sigCE"], 79)
        check(
            raw[:4] == bytes.fromhex("40010001")
            and raw[4:36] == blob(profile["network"])
            and num(raw[36:40]) == 20
            and raw[177:181] == u(operation, 2) + u(2, 2)
            and raw.endswith(sigs),
            "wrong transaction encoding",
        )
        check(
            uint(row["slot"]) == slot
            and uint(row["operation"]) == operation
            and uint(row["version"]) == 2
            and uint(row["nonce"]) == num(raw[110:118]),
            "different transaction metadata",
        )
        results = _receipt(row, raw, txid, sigs)
        result[slot] = (row, raw, (txid, sigs), results)
    check(
        len({pair[0] for _, _, pair, _ in result.values()}) == len(OPERATIONS),
        "reused transaction id",
    )
    return result


def _raw_blocks(
    data, states, clock, initial, rosters, profile, transactions, member, hashes
):
    roots = {row["day"]: blob(row["root"]) for row in rosters}
    check(
        list(roots) == list(range(clock.first_day, clock.first_day + clock.days))
        and rosters[0]["entries"] == profile["firstRoster"]["entries"],
        "wrong daily roster history",
    )
    expected_daily = [
        (day["slot"], blob(day["systemItem"], None))
        for day in profile["syntheticDays"]
        if day["slot"] <= profile["lastSlot"]
    ]
    cursor, blocks, daily, seen = 0, [], [], set()
    for height, row in enumerate(states):
        slot = uint(row["slot"])
        state = wire.state(row["state"])
        root = blob(row["root"])
        check(
            uint(row["height"]) == height == state[2]
            and uint(row["epoch"]) == slot // 8 == state[4]
            and state == unpack(blob(row["stateCE"], 420))
            and keccak(blob(row["state"], 576)) == blob(row["stateRoot"])
            and h("BlockRoot.v1", 1, blob(row["stateRoot"]), blob(row["fieldsHash"]))
            == root,
            f"different state at height {height}",
        )
        offset, position = divmod(slot, clock.slots)
        day = clock.first_day + offset
        next_list = (bytes(32), 0)
        if position >= wire.FIX_MS // clock.slot_ms:
            next_list = (roots[day + 1], (offset + 1) * clock.slots)
        check(
            state[11] == roots[day] and state[12:14] == next_list,
            f"different roster at slot {slot}",
        )
        if not height:
            check(
                slot == 0 and state == initial[-1] and root == initial[2],
                "wrong genesis",
            )
            continue
        size = num(data[cursor : cursor + 4])
        raw = data[cursor + 4 : cursor + 4 + size]
        cursor += 4 + size
        check(
            422 <= size == len(raw)
            and replay.describe((raw, state))[:2] == (slot, root)
            and uint(row["ruleVersion"]) == state[1],
            "different signed block",
        )
        name = f"history/block-{height}.ce"
        if name in hashes:
            check(raw == member(name), "different individual CE")
        system, txs = _sections(raw)
        daily.extend((slot, item) for item in system if item[:2] == b"\x00\x01")
        check(
            row["hasUserTransactions"] is bool(txs)
            and bool(txs) == (slot in transactions),
            f"wrong TXS presence at slot {slot}",
        )
        hints = ()
        if txs:
            metadata, item, pair, results = transactions[slot]
            check(
                height == uint(metadata["height"])
                and txs == [item]
                and slot not in seen
                and root == blob(metadata["root"])
                and raw[252:284] == blob(metadata["bodyRoot"])
                and raw[284:316] == results,
                "different signed transaction commitment",
            )
            hints = (pair,)
            seen.add(slot)
        else:
            check(
                raw[284:316] == list_root("TxResults.v1", []),
                "unexpected results without TXS",
            )
        blocks.append((raw, state, hints))
    check(
        cursor == len(data) and seen == transactions.keys(),
        "incomplete history or action",
    )
    check(daily == expected_daily, "daily apply does not match the pinned inputs")
    return blocks


class Frames(list):
    """Ordinary indexed relay inputs plus exported rows for comparison after replay."""

    def __init__(self, frames, finalizations, transactions):
        super().__init__(frames)
        self.finalizations = finalizations
        self.transactions = transactions


def load(directory, profile_sha256, closed_sha256, blocks_sha256, bootstrap_pin):
    """Return clock, pin, initial, lists, frames, openings.

    Frames are indexed by height minus one. Openings are keyed by actual
    slot, then by the exact lowercase 0x key. Values are raw StateProof CE.
    """
    directory = Path(directory).resolve(strict=True)
    clock, pin, initial = preflight(directory, profile_sha256, bootstrap_pin)
    hashes = parse(signed._read(directory, "CLOSED.json", closed_sha256))["sha256"]
    check(
        hashes["profile.json"] == signed._pin(profile_sha256).hex()
        and hashes["history/blocks.bin"] == signed._pin(blocks_sha256).hex()
        and all(hashes["genesis/" + name] == value for name, value in GENESIS.items()),
        "manifest does not bind expected bootstrap and history",
    )
    pending = set(hashes)

    def member(name):
        pending.remove(name)
        return signed._read(directory, name, hashes[name])

    profile = parse(member("profile.json"))
    for name in GENESIS:
        member("genesis/" + name)
    states = _state_rows(member("history/states.json"), profile["lastSlot"])
    rosters = parse(member("history/rosters.json"))
    finalizations = parse(member("history/finalizations.json"))
    rows = parse(member("history/transactions.json"))
    blocks = _raw_blocks(
        member("history/blocks.bin"),
        states,
        clock,
        initial,
        rosters,
        profile,
        _transactions(profile, rows),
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
    return clock, pin, initial, lists, Frames(frames, finalizations, rows), openings


def install(lab, source, *, stops=(), batch=8):
    """Install the full native reader in a fresh local Lab and check the realization log.

    Returns replay.install's observations, authorities and heads. Each
    available 0c1a proof is compared against the exact signed realization.
    The caller separately opens 0c29, 0c17 and 1608 under selected roots.
    """
    clock, pin, initial, lists, frames, openings = source
    check(pin == PIN and isinstance(frames, Frames), "expected pinned action archive")
    result = replay.install(
        lab, clock, pin, initial, lists, frames, stops=stops, batch=batch
    )
    recorded = result["observations"]
    check(
        list(recorded) == [row["epoch"] for row in frames.finalizations],
        "different recorded epochs",
    )
    verified = []
    for row in frames.finalizations:
        epoch = uint(row["epoch"])
        obs = recorded[epoch]
        slot = uint(row["at"])
        check(
            obs[0][1] == blob(row["root"]) and obs[1] == obs[2] == slot,
            "different finalized observation",
        )
        proof = openings.get(slot, {}).get("0x0c1a")
        if proof is not None:
            (ok,) = decode(
                ["bool"], lab.call(replay.NAME, "verifyRealization", obs, proof)
            )
            check(ok, "wrong recorded finality proof")
            verified.append(slot)
    authorities = result["authorizations"]
    check(list(authorities) == list(lists)[1:], "missing old electorate authorization")
    for day, (old, realized, slot, height) in authorities.items():
        transition = (day - clock.first_day) * clock.slots
        check(
            slot < transition
            and result["heads"][height][1] == realized
            and any(
                obs[0][1] == old and obs[0][10] == realized and obs[3] == obs[0][9]
                for obs in recorded.values()
            ),
            "unauthenticated day change",
        )
    result["verifiedRealizations"] = verified
    return result
