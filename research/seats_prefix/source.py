"""Pinned Trial 04 prefix, old block evidence and grouped BLS committee votes."""

import json
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from finality.codec import h, hx, top
from reader.codec import blob, check, parse, u
from tools.r19 import native_relay as wire
from tools.r19.rotation_prefix import _priors, _state_bytes
from tools.r19.shs_archive import entries, frames
from tools.r19.shs_frames import unpack

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "pins.json").read_bytes())
ANCHOR = blob("0x79eea38574d5f3f312318ee44fff6c1b0e465e83cbed2868a82097f0a5cdbe24")
PLAN = blob("0x7900768e8cec469246447f21513540847a6af7836922a56265a43d83a2065a78")
HEAD = blob("0xb9067f11f1c39a05561dd5c380f7deea3152eedd059c681f94f85c330a51db8b")
CONFIG = blob("0x57cf16ecdddd0e3d048a7155f4004bf12f73f4d7036e68b54ddca6292b64c7bf")


def fixed(path):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == PINS[path.name], "different Trial 04 input " + path.name)
    return data


def roster(row, day):
    items = row["entries"]
    check(row["day"] == day and len(items) == 64, "wrong electorate")
    # Reuse the point checks in batches, then check global ordering and a single sum tree.
    rows = entries(dict(entries=items[:32])) + entries(dict(entries=items[32:]))
    check(rows[31][3] < rows[32][3], "wrong order at midpoint")
    check(len({e[0] for e in rows}) == 64, "non-distinct accounts")
    leaves, packed = [], bytearray(u(64, 4))
    for i, (account, active, first, kid, key, _, weight) in enumerate(rows):
        check(active and not first and weight > 0, "unexpected seat")
        leaf = h("ChainRosterLeaf.v1", kid, account, weight, first, active)
        check(items[i]["index"] == i and items[i]["leaf"] == hx(leaf), "different seat")
        leaves.append((leaf, weight))
        packed += kid + key + account + u(weight) + bytes([first, active])
    digest, total = top(leaves, lambda a, b: (h("MerkleSumNode.v1", *a, *b), a[1] + b[1]))
    root = h("ChainRosterRoot.v1", day, 64, digest, total, total, 0)
    expected = dict(root=hx(root), top=hx(digest), keys=64, accounts=64, w=total, x=total, f=0, flags=0)
    check(all(row[k] == v for k, v in expected.items()), "different roster commitment")
    ce = bytes.fromhex("0c170001") + root + digest + u(64, 4) * 2 + u(total) * 2 + bytes(9)
    return tuple(rows), ce, bytes(packed)


def preflight(profile):
    p = parse(fixed(profile))
    start = wire.start(p)
    check(wire.pin(start) == ANCHOR and p["fixture"] is True and p["trialId"] == 4
          and p["format"] == "synthetic-old-activation-04" and p["trialFamily"] == "0x0c28"
          and (p["activeSeats"], p["fixSlot"], p["activationSlot"], p["grantSlotCount"]) == (64, 264, 288, 64),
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
    path = archive / "blocks.bin"
    fixed(path)
    batch = frames(path, [s["state"] for s in states[1:]])
    packed = b"".join(u(len(f[0])) + f[0] for f in batch)
    check(sha256(packed).hexdigest() == PINS["blocks.bin"], "changed archive")
    for row, state in zip(states, [start[-1], *(f[1] for f in batch)], strict=True):
        check(unpack(blob(row["stateCE"], 420)) == state and row["epoch"] == state[4]
              and keccak(_state_bytes(state)) == blob(row["stateRoot"]), "different native state")
    # shs_archive checked the ordered sections. Here each block after the
    # first ends with one vote covering all eight prior committee seats.
    check(not batch[0][4], "unexpected vote in the first block")
    for slot, frame in enumerate(batch[1:], 1):
        tail = frame[0][-280:]
        check(len(frame[4]) == 1 and tail[:10] == bytes.fromhex("0003000000010000010e")
              and tail[10:18] == u(slot) and tail[162:168] == bytes.fromhex("000100000008")
              and tail[168:184] == bytes.fromhex("0001") * 8, "different grouped committee vote")
    _priors(batch, states)
    return start, *lists, tuple(batch)
