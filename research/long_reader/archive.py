"""Copy only precommitted inputs into a fresh native replay directory."""

import json
from hashlib import sha256
from pathlib import Path

from eth_abi import encode

from reader.codec import check
from research.long_history import audit
from tools.r19 import compact, native_relay
from tools.r19.sepolia import raw

ANCHOR = "398767a94ba2d41dd4c096618b34bfafbaec128f585b7df17ef4dd6ef42cb2ab"
MONTH = "b96ae6aa8f29c132c295d984c2df801fe3da43182af3c7dca72c55405bc85fa4"
CE = bytes.fromhex("41030001")


def digest(b):
    return sha256(b).hexdigest()


def read(path):
    check(path.resolve() == path and path.is_file(), "expected an ordinary file")
    check(0 < path.stat().st_size <= 16_777_216, "unexpected metadata size")
    return path.read_bytes()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(data)


def save(path, fields):
    write(path, (json.dumps(fields, sort_keys=True, indent=2) + "\n").encode())


def inputs(public, work):
    pinned = read(Path(audit.__file__).resolve().with_name("anchor.json"))
    check(digest(pinned) == ANCHOR, "different initial authority")
    a = json.loads(pinned)
    bootstrap = read(public / "BOOTSTRAP.json")
    check(digest(bootstrap) == a["bootstrapSha256"], "different bootstrap")
    profile = read(public / "rows/profile.json")
    check(digest(profile) == a["profileSha256"], "different profile")
    start = native_relay.start(json.loads(profile))
    check(native_relay.pin(start) == raw(a["initial"]), "different native start")
    check(
        compact.pin(start, (bytes(32), start[-1]), raw(a["helper"])) == raw(a["anchor"]),
        "different verifier start",
    )
    write(work / "start/anchor.json", pinned)
    write(work / "start/start.abi", encode([native_relay.START], [start]))
    return a, json.loads(bootstrap)


def copy_days(public, arc, a):
    for name, pin in a["files"].items():
        body = read(public / "genesis" / name)
        check(digest(body) == pin, "different genesis file")
        write(arc / "genesis" / name, body)
    days = sha256()
    for day in range(20746, 21113):
        name = f"days/{day}.bin"
        body = read(public / name)
        days.update(day.to_bytes(4, "big") + len(body).to_bytes(8, "big") + body)
        write(arc / name, body)
    check(days.hexdigest() == a["daysSha256"], "different daily inputs")


def blocks(file, count, network, expected):
    """Stream canonical signed blocks, including the exact first month of the year."""
    seen = sha256()
    for h in range(1, count + 1):
        length = file.read(8)
        n = int.from_bytes(length, "big")
        check(len(length) == 8 and 480 <= n <= 65_536, "bad signed block length")
        b = file.read(n)
        check(len(b) == n and b[:4] == CE, "bad block encoding")
        check(b[8:40] == network, "different chain")
        check(b[40:44] == min(18, 1 + h // 288).to_bytes(4, "big"), "wrong rule")
        check(b[44:60] == h.to_bytes(8, "big") * 2, "expected dense slot and height")
        seen.update(length + b)
        if h == 8952:
            check(seen.hexdigest() == MONTH, "changed month prefix")
        yield h, b
    check(not file.read(1) and seen.hexdigest() == expected, "different signed history")


def prepare(public, work, which):
    # Validate all sender-supplied files. Native replay still has to derive
    # the same records, roots, votes, rosters and openings independently.
    report = audit.audit(public, which)
    anchor, bootstrap = inputs(public, work)
    path = work / which
    arc, source = path / "archive", public / which
    copy_days(public, arc, anchor)
    tip_bytes = read(source / "tip.json")
    tip = json.loads(tip_bytes)
    for key in ("name", "network", "genesisRoot", "releaseSha256", "daysSha256", "slotMs", "tdhFromSlot"):
        check(tip[key] == bootstrap[key], "different " + key)
    history = audit.PINS[which][0]
    count = audit.HEIGHT[which]
    check(
        tip["height"] == count and raw(tip["historySha256"]).hex() == history, "different height or history"
    )
    with (source / "blocks.bin").open("rb") as f:
        for h, b in blocks(f, count, raw(anchor["network"]), history):
            write(arc / "blocks" / f"{h}.bin", b)
    pin = {
        "name": "long6529a",
        "genesisRoot": anchor["genesisRoot"],
        "releaseSha256": anchor["files"]["release-schedule"],
        "daysSha256": anchor["daysSha256"],
        "slotMs": 300000,
        "tdhFromSlot": None,
        "height": count,
        "historySha256": history,
        "head": tip["head"],
        "finalizedRoot": tip["finalizedRoot"],
        "finalizedHeight": tip["finalizedHeight"],
        "finalizedEpoch": tip["finalizedEpoch"],
        "recordSha256": tip["recordSha256"],
    }
    write(path / "tip.json", tip_bytes)
    save(arc / "PIN-descendant.json", pin)
    return report, anchor, pin
