"""Independent CE and state-opening checks for the synthetic 0c29 day change."""

from dataclasses import dataclass
from hashlib import sha256

from eth_hash.auto import keccak

from identity.verify import member
from reader.codec import blob, check, num, parse, u
from research.r20_list import parse_list
from research.r20_list.codec import ENTRY, FIELDS, SCHEMA
from research.r20_native.day1 import CLOSED
from tools.r19.daily_cost import hx
from tools.r19.state_fixture import verify_absent

from .model import h

PLAN_KEY = "0x0c290000510b"
ROSTER_KEY = "0x0c170000510b"
OLD_KEY = "0x0c170000510a"


@dataclass(frozen=True)
class PublicBlock:
    fields: bytes
    words: tuple


def verified_openings(folder, openings, states, *, archive_pin=CLOSED):
    # load() has already checked the manifest. Check these exact second reads as well.
    manifest = (folder / "CLOSED.json").read_bytes()
    check(sha256(manifest).hexdigest() == archive_pin, "changed archive")
    files = parse(manifest)["sha256"]
    values = {}
    yes = no = 0
    for slot, items in openings.items():
        state = states[slot]
        data = blob(state["state"], 576)
        block = PublicBlock(
            blob(state["fieldsHash"]),
            tuple(data[i : i + 32] for i in range(0, 576, 32)),
        )
        check(
            h("BlockRoot.v1", u(1, 32), keccak(data), block.fields)
            == blob(state["root"]),
            "different native root",
        )
        name = f"history/open-{slot}.json"
        data = (folder / name).read_bytes()
        check(sha256(data).hexdigest() == files[name], "changed proof")
        row = parse(data)
        values[slot] = {}
        for label, proof in items.items():
            key = blob(label, None)
            if row[label]["value"] is None:
                verify_absent(block, key, proof)
                no += 1
            else:
                value = (
                    key[:2]
                    + b"\0\1"
                    + member(hx(proof), block.fields, block.words, key)
                )
                check(
                    value == blob(row[label]["value"], None, limit=4096), "different CE"
                )
                values[slot][label] = value
                yes += 1
    return values, {"present": yes, "absent": no}


def entries(day, items, record):
    raw = u(len(items), 4) + b"".join(
        ENTRY.pack(kid, pk, acct, weight, first, active)
        for acct, active, first, kid, pk, _, weight in items
    )
    return parse_list(day, raw, record)


def credit(values, roster, slot, epoch, *, prior=False):
    mask = values[slot]["0x0c19" + u(epoch).hex()]
    check(
        mask[:8] == bytes.fromhex("0c19000100000001")
        and len(mask) == 9
        and mask[8] < 64,
        "wrong six-seat participation",
    )
    # In this gapless fixture each first inclusion has the matching source and target.
    # The EVM replay independently checks those conditions and each signature.
    present = mask[8]
    amount = sum(
        x[6] for i, x in enumerate(roster) if (present >> i) & 1 and x[1] and not x[2]
    )
    ffg = values[slot]["0x0c1a"]
    check(
        len(ffg) == 149 and num(ffg[125:133] if prior else ffg[133:141]) == amount,
        "wrong support",
    )
    return present, amount


def audit(folder, loaded):
    clock, pin, initial, lists, frames, openings = loaded
    states_raw = (folder / "history/states.json").read_bytes()
    manifest = (folder / "CLOSED.json").read_bytes()
    check(
        sha256(manifest).hexdigest() == CLOSED
        and sha256(states_raw).hexdigest()
        == parse(manifest)["sha256"]["history/states.json"],
        "changed states",
    )
    states = parse(states_raw)
    v, summary = verified_openings(folder, openings, states)
    check(PLAN_KEY not in v[263] and ROSTER_KEY not in v[263], "early list")
    old = entries(20746, lists[20746], v[264][OLD_KEY])
    new = entries(20747, lists[20747], v[264][ROSTER_KEY])
    check(
        old.root == initial[-1][11]
        and old.keys == new.keys
        and old.weights == new.weights
        and old.root != new.root
        and old.entries == new.entries,
        "unexpected list change",
    )
    # The ordinary decoder requires version 20. Only this exact, pre-pinned test
    # uses the old active prefix with version 1 and a separate network ID.
    check(
        clock.first_day == 20746
        and clock.slots == 288
        and clock.slot_ms == 300000
        and len(frames) == 328,
        "different grid",
    )
    expected = SCHEMA + FIELDS.pack(
        old.root,
        288,
        20747,
        new.root,
        initial[4][0],
        1,
        1,
        new.count,
        new.w,
        new.x,
        new.f,
        new.flags,
        keccak(new.keys),
        keccak(new.weights),
    )
    check(
        len(expected) == 211
        and all(v[i][PLAN_KEY] == expected for i in range(264, 329)),
        "different handover record",
    )
    for i in range(263, 329):
        s = frames[i - 1][1]
        rule = 1 + int(i >= 288)
        check(
            s[1] == rule
            and s[16] == initial[4][rule - 1]
            and s[11] == (old if rule == 1 else new).root,
            "wrong prefix",
        )
        if 264 <= i <= 287:
            check(s[12:14] == (new.root, 288), "next root or slot")
    support = {}
    for i in (279, 286, 287, 311, 319, 327, 328):
        day = 20746 + int(i >= 288)
        mask, total = credit(
            v, lists[day], i, (i - 1) // 8 if i == 328 else i // 8, prior=i == 328
        )
        support[str(i)] = {"mask": mask, "weight": total}
    check(
        [x["weight"] for x in support.values()]
        == [90000, 71000, 90000, 90000, 88000, 70000, 88500]
        and support["328"]["mask"] == 62,
        "different timing",
    )
    summary.update(
        bootstrap=hx(pin),
        handover=hx(keccak(expected)),
        old=hx(old.root),
        new=hx(new.root),
        keys=hx(new.keys_hash),
        weights=hx(new.weights_hash),
        support=support,
        minimum=max(2 * old.x, old.w - old.f) // 3 + 1,
    )
    return summary, new
