"""Pinned multi-committee native metadata and the complete signed BLS prefix."""

import json
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import h, hx
from reader.codec import _unique, blob, check, parse, u
from tools.r19 import native_relay as wire
from tools.r19.rotation_prefix import _priors, _state_bytes
from tools.r19.shs_archive import frames
from tools.r19.shs_frames import unpack

from .build import groups
from .pages import opened, tree

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Profile:
    trial: int
    anchor: bytes
    config: bytes
    plan: bytes
    head: bytes | None


def profile(size):
    groups(size)
    pins = parse((HERE / f"pins-{size}.json").read_bytes())
    return Profile(pins["trial"], *(blob(pins[k]) for k in ("anchor", "config", "plan")),
                   blob(pins["head"]) if pins["head"] is not None else None)


def fixed(path, size):
    groups(size)
    expected = parse((HERE / f"pins-{size}.json").read_bytes())["sha256"][path.name]
    data = path.read_bytes()
    check(sha256(data).hexdigest() == expected, "different signed archive input " + path.name)
    return data


def read(path, size):
    data = fixed(path, size)
    # Two full public lists can exceed the small reader's 5 MB limit. Only
    # hash-pinned, larger native JSON inputs take this path.
    if len(data) <= 5_000_000:
        return parse(data)
    check(len(data) <= 16_000_000, "unsupported archive size")
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique)


def vote_shape(frame, slot, size):
    n = size // 8
    mask = (1 << len(groups(size))) - 1
    tail = frame[0][-(264 + 2 * n):]
    check(len(frame[4]) == 1 and tail[:6] == bytes.fromhex("000300000001")
          and tail[6:10] == u(254 + 2 * n, 4) and tail[10:18] == u(slot)
          and tail[162:168] == u(mask, 2) + u(n, 4)
          and tail[168:-96] == bytes.fromhex("0001") * n, "different grouped committee vote")


def roster(row, day, size):
    check(row["day"] == day, "wrong roster day")
    rows = opened(row, size)
    root, (total, active, first), levels, packed = tree(rows, day)
    top = levels[-1][0][0]
    accounts = len({r[0] for r in rows})
    check(accounts == size and total == active and first == 0, "different membership")
    for i, (item, leaf, entry) in enumerate(zip(row["entries"], levels[0], rows, strict=True)):
        check(item["index"] == i and item["leaf"] == hx(leaf[0]) and entry[1] and not entry[2]
              and entry[-1] > 0, "different native seat")
    expected = dict(root=hx(root), top=hx(top), keys=size, accounts=size, w=total, x=active, f=first, flags=0)
    check(all(row[k] == v for k, v in expected.items()), "different roster commitment")
    ce = bytes.fromhex("0c170001") + root + top + u(size, 4) * 2 + u(total) * 2 + bytes(9)
    encoded = u(size, 4) + b"".join(packed[k:k + 122] for k in range(0, len(packed), 218))
    return rows, ce, encoded


def preflight(path, size):
    pins = profile(size)
    p = parse(fixed(path, size))
    start = wire.start(p)
    check(wire.pin(start) == pins.anchor and p["fixture"] is True and p["trialId"] == pins.trial
          and p["format"] == f"synthetic-old-activation-{pins.trial:02}" and p["trialFamily"] == "0x0c28"
          and (p["activeSeats"], p["fixSlot"], p["activationSlot"], p["grantSlotCount"]) == (size, 264, 288, 64),
          "different trial or bootstrap")
    cfg = h("NativeShsConfig.v1", start[-1][0], start[1], start[4][-1], 288, 1, 1)
    check(cfg == blob(p["configPin"]) == pins.config and h("RegisteredShsWindow.v1", pins.anchor, cfg) == pins.plan,
          "different registered mode")
    check(roster(p["firstRoster"], 20746, size)[1][4:36] == start[-1][11], "wrong initial roster")
    return start


def package(archive, size):
    """Return the four native LAYOUT components. Only replay verifies the signatures."""
    archive = Path(archive)
    pins = profile(size)
    check(pins.head is not None, "old archive not sealed")
    start = preflight(archive / "profile.json", size)
    states = read(archive / "states.json", size)
    check(len(states) == 288 and blob(states[0]["root"]) == start[2] and blob(states[-1]["root"]) == pins.head,
          "wrong prefix endpoints")
    lists = []
    for day, row in enumerate(read(archive / "rosters.json", size), 20746):
        rows, ce, packed = roster(row, day, size)
        check(ce == fixed(archive / f"roster-{day}.ce", size) and packed == fixed(archive / f"entries-{day}.bin", size),
              "different roster bytes")
        lists.append(rows)
    check(len(lists) == 2, "expected two rosters")
    expected = parse((HERE / f"pins-{size}.json").read_bytes())
    check(states[264]["root"] == expected["checkpoint"] and
          [sum(entry[-1] for entry in rows) for rows in lists] == [expected["active"], expected["incoming"]],
          "different fixing block or election totals")
    check(all(a[3] == b[3] and a[-1] != b[-1] for a, b in zip(*lists, strict=True)),
          "expected changed weights and stable key order")
    path = archive / "blocks.bin"
    signed = fixed(path, size)
    batch = frames(path, [s["state"] for s in states[1:]])
    packed = b"".join(u(len(f[0])) + f[0] for f in batch)
    check(packed == signed, "changed archive")
    for row, state in zip(states, [start[-1], *(f[1] for f in batch)], strict=True):
        check(unpack(blob(row["stateCE"], 420)) == state and row["epoch"] == state[4]
              and keccak(_state_bytes(state)) == blob(row["stateRoot"]), "different native state")
    check(not batch[0][4], "unexpected vote in the first block")
    for slot, frame in enumerate(batch[1:], 1):
        vote_shape(frame, slot, size)
    _priors(batch, states)
    return start, *lists, tuple(batch)
