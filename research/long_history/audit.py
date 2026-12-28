"""Check a closed synthetic archive without a signer, node or network.

Verify the fixed input pins, every signed block's framing, ancestry, context,
day application, vote timing and history leaf, and all projection files.
Independent native replay remains necessary for signature and execution checks.
"""

import argparse
from collections import Counter
from hashlib import file_digest, sha256
import json
from pathlib import Path
import time

from eth_hash.auto import keccak

BOOT = "668ae022b474ebb2115c8ffbf3d4ca4688aecbb1cd918e2a8cc7ec3f22ece824"
ANCHOR = "398767a94ba2d41dd4c096618b34bfafbaec128f585b7df17ef4dd6ef42cb2ab"
FIRST = 20746
HEIGHT = {"month": 8952, "year": 105432}
# Signed CE, ordered history leaves, native record list, all stable output bytes.
PINS = {
    "month": (
        "b96ae6aa8f29c132c295d984c2df801fe3da43182af3c7dca72c55405bc85fa4",
        "2acfb2eb5438bd3dc1bc3e6265c9548eed21c65c0117130ef51073432c28b97d",
        "16d395da55105e45a3aa3fb1bbfaf60337ae6b2aaa3165d853684bdbf76755fb",
        "f3941a2b2b179e5cbd47c27087a1bfb17f9c624590d47ba8f3e00dd10f51bf28",
    ),
    "year": (
        "92718c0cb60437cf7d1c00fcabc5c5d85e5cebee46caf5c51e7c8dd3c064b549",
        "da0af5e779d59421b6956f9e94aca0705fd45159d88402ecc1f937788d770190",
        "323cf6127a3fa732eb4bfa23a3e0d5c7486a614e208277aeccc33329b3789df0",
        "1a715fd1c4814277d21bd1d1964b75c0c60e376efee28681f346edfd7dd8a3a9",
    ),
}


def hx(data):
    return "0x" + data.hex()


def num(data):
    return int.from_bytes(data, "big")


def word(n):
    return n.to_bytes(32, "big")


def digest(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def tag(name):
    return keccak(("6529." + name).encode())


HEADER, ROOT, HISTORY = map(tag, ["BlockHeaderFields.v1", "BlockRoot.v1", "TxHistoryLeaf.v2"])
EMPTY_SECTION = keccak(tag("BodySection.v1") + word(0) + word(0))


def require(condition, label, height=0):
    if not condition:
        raise ValueError(f"{label} at height {height}")


def inventory(folder):
    """Hash all named outputs. Omit only machine-specific elapsed time and memory."""
    stable = sha256()
    entries = sorted((f.relative_to(folder).as_posix(), f) for f in folder.rglob("*") if f.is_file())
    for name, path in entries:
        if name == "tip.json" or name.startswith("tips/"):
            tip = load(path)
            del tip["elapsedMs"], tip["peakWorkingSetBytes"]
            value = sha256(json.dumps(tip, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        else:
            value = digest(path)
        stable.update(f"{name} {value}\n".encode())
    return stable.hexdigest()


def bootstrap(public):
    anchor_path = Path(__file__).with_name("anchor.json")
    require(digest(anchor_path) == ANCHOR and digest(public / "BOOTSTRAP.json") == BOOT, "bootstrap pin")
    anchor = load(anchor_path)
    boot = load(public / "BOOTSTRAP.json")
    require(anchor["bootstrapSha256"] == BOOT and boot["testOnly"] is True, "synthetic identity")
    genesis = public / "genesis"
    require({p.name: digest(p) for p in genesis.iterdir()} == anchor["files"], "genesis inputs")
    require(digest(public / "rows/profile.json") == anchor["profileSha256"], "profile")
    days = public / "days"
    numbers = range(FIRST, FIRST + 367)
    require({p.name for p in days.iterdir()} == {f"{day}.bin" for day in numbers}, "daily list")
    history = sha256()
    for day in numbers:
        data = (days / f"{day}.bin").read_bytes()
        history.update(day.to_bytes(4, "big") + len(data).to_bytes(8, "big") + data)
    require(history.hexdigest() == anchor["daysSha256"], "daily inputs")
    return boot


def sections(body, h):
    require(body[:4] == bytes.fromhex("41020001"), "body encoding", h)
    pos = 8
    result = {}
    for _ in range(num(body[4:8])):
        kind = num(body[pos:pos+2])
        count = num(body[pos+2:pos+6])
        pos += 6
        # Only context, daily system items and prior-slot votes occur here.
        require(max(result, default=0) < kind <= 3 and 1 <= count <= 2, "body section", h)
        items = []
        for _ in range(count):
            width = num(body[pos:pos+4])
            pos += 4
            require(0 < width <= len(body) - pos, "item length", h)
            items.append(body[pos:pos+width])
            pos += width
        result[kind] = items
    require(pos == len(body) and len(result.get(1, ())) == 1, "body length", h)
    return result


def check_rosters(rosters, wallets, count):
    require([r["day"] for r in rosters] == list(range(FIRST, FIRST + count)), "roster days")
    require(len({r["root"] for r in rosters}) == count, "roster roots")
    entries = rosters[0]["entries"]
    accounts = {"0x" + "00" * 12 + w[2:] for w in wallets}
    require(len(entries) == len({e["keyId"] for e in entries}) == len(accounts) == 6
            and {e["account"] for e in entries} == accounts, "synthetic accounts")
    require(all(e["active"] is True and e["weight"] == 1 for e in entries), "validator activity")
    for i, roster in enumerate(rosters):
        require(roster["entries"] == entries and (roster["w"], roster["x"], roster["f"]) == (6, 6, 0),
                "daily roster", i * 288)


def read_frame(public, b, h, parent, network, rosters, roots):
    """Recompute BlockRoot.v1 using the native v1 CE header offsets."""
    day = FIRST + h // 288
    rule = min(1 + h // 288, 18)
    size, resources = num(b[316:320]), num(b[322:326])
    start = 326 + 25 * resources + 96
    require(b[:8] == bytes.fromhex("4103000141010001") and b[8:40] == network and b[60:92] == parent,
            "ancestry", h)
    require(num(b[40:44]) == rule and num(b[44:52]) == num(b[52:60]) == h, "clock", h)
    require(1 <= resources <= 8 and size == len(b) - start and b[320:322] == b"\0\1", "body length", h)
    fields = keccak(HEADER + network + word(rule) + word(h) + word(h) + parent + b[92:124] + keccak(b[124:220])
                    + b[252:316] + word(size) + word(1) + keccak(b[322:start-96]))
    root = keccak(ROOT + word(1) + b[220:252] + fields)
    payload = sections(b[start:], h)
    ctx = payload[1][0]
    ms = FIRST * 86400000 + h * 300000
    require(len(ctx) == 128 and num(ctx[:8]) == h and num(ctx[8:16]) == ms and num(ctx[16:24]) == h // 8
            and num(ctx[24:28]) == day and num(ctx[28:32]) == rule and ctx[32:96] == b[60:124], "context", h)
    leaf = keccak(HISTORY + word(h) + word(ms) + keccak(ctx) + EMPTY_SECTION + word(0))
    votes = payload.get(3, [])
    expected = int((h - 1) % 8 in (1, 2, 3, 5, 6, 7))
    require(len(votes) == expected, "vote count", h)
    if votes:
        vote = votes[0]
        epoch = (h - 1) // 8
        require(len(vote) == 256 and num(vote[:8]) == h - 1 and vote[8:40] == parent, "prior-slot vote", h)
        require(num(vote[80:88]) == epoch and vote[88:120] == roots[epoch * 8], "vote target", h)
        require(hx(vote[120:152]) == rosters[(h - 1) // 288]["root"], "vote roster", h)
    system = payload.get(2, [])
    require(bool(system) == (h % 288 == 52), "daily slot", h)
    if system:
        data = (public / "days" / f"{day}.bin").read_bytes()
        require(b"\0\1" + data[17:301] in system, "TDH day bytes", h)
        require(sorted(num(x[:2]) for x in system) == ([1, 2] if rule >= 5 else [1]), "daily actions", h)
    return root, leaf, len(votes), len(system)


def index(folder, pin, n):
    rows = {int(f.stem) for f in (folder / "rows").glob("*.json") if f.stem.isdecimal()}
    openings = {f.name for f in (folder / "openings").glob("*.json")}
    tips = {int(f.stem): load(f) for f in (folder / "tips").glob("*.json")}
    end = [d * 288 + 24 for d in [1, 7, 17, 30, 31, 365, 366] if d * 288 + 24 <= n]
    require(set(tips) == {40, *range(288, n + 1, 288), *end} and tips[n] == pin, "tip set", n)
    require(len(openings) == pin["openingCount"] and 1 in rows, "proof count", n)
    for h in tips:
        t = h // 8 - 1
        require({h - 24, h - 23, *range(h - 9, h + 1)} <= rows, "sparse window", h)
        require({f"p{t}.json", f"{t}.json", f"{t+1}.json"} <= openings, "openings", h)
    return rows, tips


def audit(public, which):
    now = time.monotonic()
    expected_ce, expected_leaf, expected_records, stable = PINS[which]
    boot = bootstrap(public)
    folder = public / which
    pin = load(folder / "tip.json")
    n = HEIGHT[which]
    require((pin["historySha256"], pin["leavesSha256"], pin["recordListSha256"]) ==
            ("0x" + expected_ce, expected_leaf, expected_records), "published history", n)
    require(pin["bootstrapSha256"] == BOOT and pin["externalPinSha256"] == ANCHOR, "anchor", n)
    require(pin["height"] == n and pin["name"] == "long6529a"
            and digest(folder / "rows/profile.json") == boot["profileSha256"].removeprefix("0x"), "profile", n)
    network = bytes.fromhex(boot["network"].removeprefix("0x"))
    head = bytes.fromhex(boot["genesisRoot"].removeprefix("0x"))
    rows, tips = index(folder, pin, n)
    rosters = load(folder / "rows/rosters.json")
    check_rosters(rosters, boot["wallets"], n // 288 + 1)
    rec_bytes = (folder / "rows/records.jsonl").read_bytes().splitlines(keepends=True)
    records = [json.loads(line) for line in rec_bytes]
    require([r["epoch"] for r in records] == list(range(2, n // 8 - 1)), "epoch coverage", n)
    hist, leaves, recs = sha256(), sha256(), sha256()
    roots = {0: head}
    count = Counter()
    with (folder / "blocks.bin").open("rb") as f, (folder / "leaves.bin").open("rb") as g:
        for h in range(1, n + 1):
            width = f.read(8)
            require(len(width) == 8 and 400 <= num(width) <= 65536, "block length", h)
            b = f.read(num(width))
            hist.update(width + b)
            head, leaf, votes, items = read_frame(public, b, h, head, network, rosters, roots)
            require(g.read(32) == leaf, "history leaf", h)
            leaves.update(leaf)
            count["votes"] += votes
            count["applies"] += int(items > 0)
            count["attests"] += int(items == 2)
            if h in rows:
                row = load(folder / "rows" / f"{h}.json")
                require(row["raw"] == hx(b) and row["root"] == hx(head), "exported row", h)
            if h % 8 == 0:
                roots[h] = head
                if h >= 32:
                    k = h // 8 - 4
                    r = records[k]
                    require(r["height"] == r["slot"] == h - 16 and r["root"] == hx(roots[h - 16])
                            and r["seenAtHeight"] == r["seenAtSlot"] == h, "realization", h)
                    recs.update(rec_bytes[k])
            if h in tips:
                t = tips[h]
                require(t["head"] == hx(head) and t["historySha256"] == hx(hist.digest())
                        and t["leavesSha256"] == leaves.hexdigest() and t["recordListSha256"] == recs.hexdigest()
                        and t["recordSha256"] == r["recordSha256"] and t["finalizedRoot"] == r["root"]
                        and t["finalizedEpoch"] == r["epoch"] and t["finalizedHeight"] == r["height"], "prefix", h)
            if which == "year" and h == HEIGHT["month"]:
                require(hist.hexdigest() == PINS["month"][0], "month prefix", h)
        require(f.read(1) == g.read(1) == b"", "archive tail", n)
    require(digest(folder / "rows/record.bin") == pin["recordSha256"], "final record file", n)
    require(inventory(folder) == stable, "projection digest", n)
    return dict(snapshot=which, height=n, head=hx(head), historySha256=hx(hist.digest()), records=len(records),
                elapsedMs=pin["elapsedMs"], peakBytes=pin["peakWorkingSetBytes"], duties=dict(count), tips=len(tips),
                fullRows=len(rows), openings=pin["openingCount"], rosters=len(rosters),
                auditSeconds=round(time.monotonic() - now, 3),
                inventorySha256=stable, ceSize=(folder / "blocks.bin").stat().st_size)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", type=Path)
    ap.add_argument("snapshot", choices=PINS)
    args = ap.parse_args()
    print(json.dumps(audit(args.directory, args.snapshot), indent=2))
