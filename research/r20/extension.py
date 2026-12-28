"""Bind the signed 329..344 continuation to the unchanged day-one archive."""

from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import blob, check, num, parse
from research.r20_native import day1
from research.r20_native.replay import describe
from research.r20_native.source import package
from tools.r19.native_relay import state
from tools.r19.shs_frames import unpack

CONTINUATION = "b932adc2ccf60fef6df22c91f138d51c0f865cf456b1e3a3ae470073cf326e31"
CLOSED = "c554f2040b852d73a69502edc68bf74ea66ae50fa5b31068b0442857e90d9015"
BLOCKS = "7aa592d048811188d35ca3f40a39fd6cd642eba1d0474a523d43ef1a69e9c2c7"
PARENT = "0xa3168c2ce1fe6f8de25933a8e0b3723e964b7a38821f06beddb0cde662b0427d"


def read(folder, name, pin):
    b = (Path(folder) / name).read_bytes()
    check(sha256(b).hexdigest() == pin, "input changed: " + name)
    return b


def load(folder, previous):
    clock, pin, initial, lists, original, openings = day1.load(previous)
    old = parse(read(previous, "CLOSED.json", day1.CLOSED))["sha256"]
    hashes = parse(read(folder, "CLOSED.json", CLOSED))["sha256"]
    plan = parse(read(folder, "CONTINUATION.json", CONTINUATION))
    check(
        plan["sourceSHA256"] == day1.CLOSED
        and plan["profileSHA256"] == day1.PROFILE
        and plan["existingBlocksSHA256"] == day1.BLOCKS
        and plan["first"] == 329
        and plan["last"] == 344
        and plan["priorBlockRoot"] == PARENT
        and plan["nativeSchedule"] == "unchanged"
        and plan["newApplicationTransactions"] == 0
        and describe(original[-1])[1] == blob(PARENT),
        "bad continuation",
    )
    changed = {name for name in old if hashes.get(name) != old[name]}
    check(
        len(hashes) == 447
        and hashes["history/blocks.bin"] == BLOCKS
        and hashes["CONTINUATION.json"] == CONTINUATION
        and changed
        == {"history/blocks.bin", "history/finalizations.json", "history/states.json"},
        "old evidence mismatch",
    )
    files = {name: read(folder, name, digest) for name, digest in hashes.items()}
    raw = files["history/blocks.bin"]
    before = read(previous, "history/blocks.bin", day1.BLOCKS)
    check(raw.startswith(before), "different prefix")
    for name in ("history/finalizations.json", "history/states.json"):
        rows = parse(read(previous, name, old[name]))
        check(parse(files[name])[: len(rows)] == rows, "prior history changed")
    states = parse(files["history/states.json"])
    check(len(states) == 345 and states[328]["root"] == PARENT, "bad state count")
    signed = [(x[0], x[1], ()) for x in original]
    offset = len(before)
    for slot in range(329, 345):
        width = num(raw[offset : offset + 4])
        data = raw[offset + 4 : offset + 4 + width]
        offset += 4 + width
        row = states[slot]
        fields = state(row["state"])
        check(
            len(data) == width
            and data == files[f"history/block-{slot}.ce"]
            and row["height"] == row["slot"] == slot
            and row["hasUserTransactions"] is False
            and fields == unpack(blob(row["stateCE"], 420))
            and keccak(blob(row["state"], 576)) == blob(row["stateRoot"])
            and describe((data, fields))[:2] == (slot, blob(row["root"])),
            "different frame",
        )
        signed.append((data, fields, ()))
        prefix = (
            bytes.fromhex("411400010001")
            + blob(row["fieldsHash"])
            + blob(row["stateCE"], 420)
        )
        openings[slot] = {}
        for key, item in parse(files[f"history/open-{slot}.json"]).items():
            path = blob(item["proof"], None, limit=16384)
            check(path.startswith(prefix), "wrong opening state")
            openings[slot][key] = path
    check(offset == len(raw), "unconsumed archive")
    new_lists, frames = package(
        clock, initial, parse(files["history/rosters.json"]), signed
    )
    check(
        lists == new_lists and frames[:328] == original and len(frames) == 344,
        "different native inputs",
    )
    return clock, pin, initial, lists, frames, openings
