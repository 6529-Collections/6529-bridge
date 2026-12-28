"""Pinned Trial 05 native metadata and the complete signed BLS prefix."""

import json
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import h, hx
from reader.codec import blob, check, parse, u
from tools.r19 import native_relay as wire
from tools.r19.rotation_prefix import _priors, _state_bytes
from tools.r19.shs_archive import frames
from tools.r19.shs_frames import unpack

from .pages import SIZE, opened, tree

HERE = Path(__file__).resolve().parent
HEAD = blob("0x3ce724ee1ca7f3ac14043633a608e851a59925e940bbab585d0492d41b6ff0bb")
PINS = json.loads((HERE / "pins.json").read_bytes())
ANCHOR = blob("0x0cb944fba0872c37606bf5ab8772594ed535cc6c124f0f2f5c44b12804ba801c")
PLAN = blob("0xc52422c57ef86c050bc9781ca4943cf1faaa9ebaf55d156da5fbfcf708138e2a")
CONFIG = blob("0x8fec8c04dd5b5145494f1b882ffc4182fd521f6304ca66361233e3f0ccff3dbf")


def fixed(path):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == PINS[path.name], "different Trial 05 input " + path.name)
    return data


def roster(row, day):
    check(row["day"] == day, "wrong roster day")
    rows = opened(row)
    root, (total, active, first), levels, packed = tree(rows, day)
    top = levels[-1][0][0]
    accounts = len({r[0] for r in rows})
    check(accounts == SIZE and total == active and first == 0, "different membership")
    for i, (item, leaf, entry) in enumerate(zip(row["entries"], levels[0], rows, strict=True)):
        check(item["index"] == i and item["leaf"] == hx(leaf[0]) and entry[1] and not entry[2]
              and entry[-1] > 0, "different native seat")
    expected = dict(root=hx(root), top=hx(top), keys=SIZE, accounts=SIZE, w=total, x=active, f=first, flags=0)
    check(all(row[k] == v for k, v in expected.items()), "different roster commitment")
    ce = bytes.fromhex("0c170001") + root + top + u(SIZE, 4) * 2 + u(total) * 2 + bytes(9)
    encoded = u(SIZE, 4) + b"".join(packed[k:k + 122] for k in range(0, len(packed), 218))
    return rows, ce, encoded


def preflight(profile):
    p = parse(fixed(profile))
    start = wire.start(p)
    check(wire.pin(start) == ANCHOR and p["fixture"] is True and p["trialId"] == 5
          and p["format"] == "synthetic-old-activation-05" and p["trialFamily"] == "0x0c28"
          and (p["activeSeats"], p["fixSlot"], p["activationSlot"], p["grantSlotCount"]) == (1000, 264, 288, 64),
          "different trial or bootstrap")
    cfg = h("NativeShsConfig.v1", start[-1][0], start[1], start[4][-1], 288, 1, 1)
    check(cfg == blob(p["configPin"]) == CONFIG and h("RegisteredShsWindow.v1", ANCHOR, cfg) == PLAN,
          "different registered mode")
    check(roster(p["firstRoster"], 20746)[1][4:36] == start[-1][11], "wrong initial roster")
    return start


def package(archive):
    """Return the four native LAYOUT components. Only replay verifies the signatures."""
    archive = Path(archive)
    start = preflight(archive / "profile.json")
    states = parse(fixed(archive / "states.json"))
    check(len(states) == 288 and blob(states[0]["root"]) == start[2] and blob(states[-1]["root"]) == HEAD,
          "wrong prefix endpoints")
    lists = []
    for day, row in enumerate(parse(fixed(archive / "rosters.json")), 20746):
        rows, ce, packed = roster(row, day)
        check(ce == fixed(archive / f"roster-{day}.ce") and packed == fixed(archive / f"entries-{day}.bin"),
              "different roster bytes")
        lists.append(rows)
    check(len(lists) == 2, "expected two rosters")
    check(all(a[3] == b[3] and a[-1] != b[-1] for a, b in zip(*lists, strict=True)),
          "expected changed weights and stable key order")
    path = archive / "blocks.bin"
    fixed(path)
    batch = frames(path, [s["state"] for s in states[1:]])
    packed = b"".join(u(len(f[0])) + f[0] for f in batch)
    check(sha256(packed).hexdigest() == PINS["blocks.bin"], "changed archive")
    for row, state in zip(states, [start[-1], *(f[1] for f in batch)], strict=True):
        check(unpack(blob(row["stateCE"], 420)) == state and row["epoch"] == state[4]
              and keccak(_state_bytes(state)) == blob(row["stateRoot"]), "different native state")
    # shs_archive checked ordered sections. This fixture has one full
    # native 125-voter aggregate for the prior duty in each subsequent slot.
    check(not batch[0][4], "unexpected vote in the first block")
    for slot, frame in enumerate(batch[1:], 1):
        tail = frame[0][-514:]
        check(len(frame[4]) == 1 and tail[:10] == bytes.fromhex("000300000001000001f8")
              and tail[10:18] == u(slot) and tail[162:168] == bytes.fromhex("00010000007d")
              and tail[168:418] == bytes.fromhex("0001") * 125, "different grouped committee vote")
    _priors(batch, states)
    return start, *lists, tuple(batch)
