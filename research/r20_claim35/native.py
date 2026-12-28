"""Recover daily membership and exact observations from the sealed 1,024-seat trial."""

import json
from dataclasses import dataclass
from hashlib import sha256

from eth_hash.auto import keccak

from reader.codec import check, node, num, tagged, u, word
from research.r20.model import commitment
from research.r20_bindings.codec import decode
from research.r20_large_meter.evidence import FIELDS, point, read
from research.r20_resume.archive import CONTROLLER, payload
from tools.r19.shs_cost import hx, raw
from tools.r19.state_fixture import DAILY_NETWORK

CLOSED = "fad859e41036c2550aa5d40fc52a596c5d538785d063a394b88259c7d9eb86b9"
COMPARISON = "7716417cb01682194e7bee310351ba814c82d9ca96be898ef9759c659088a007"
CONTROLLER_CODE = "0xd733e8c15a9e45f0870a891398866ed84a1669eac6b526eff7bae98ed0fca97f"
MODULES = "0x7865094cb12ac2c2beddbb91b666aa128d454ebb068717c2ca397e29f8bd7b63"
BOOTSTRAP = "0xc6dd73af363bdee03a767c632b7cea9907741b3db889800855c0ae27c9a1c20e"
TARGET = "0xcf65c0326df6a121e2ae7c5dd8c1953e54bc525e087e8b8f55047e5319308897"
RUNS = {
    "full-4-8": "split35/full",
    "race-4-8": "race35/race",
    "release-4-8": "split35/release",
    "reuse-1-2-3-4-5-6-8": "smallsteps35/reuse",
    "reuse-2-4-6-8": "four35/reuse",
    "reuse-4-8": "split35/reuse",
    "seed-4-8": "split35/seed",
}
N = 1024


def pinned(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest, f"changed input {path.name}")
    return data


@dataclass(frozen=True)
class Export:
    header: tuple
    wallets: tuple
    standings: tuple
    levels: tuple
    wallet_root: bytes
    cycle_root: bytes

    def opening(self, index):
        check(0 <= index < N, "export index")
        siblings = tuple(row[(index >> d) ^ 1] for d, row in enumerate(self.levels))
        return self.standings[index], index, siblings


def daily(day):
    """This profile has singleton CIDs and a full binary tree of 1,024 addresses."""
    item = raw(day["systemItem"])
    check(len(item) == 286 and item[:2] == b"\x00\x01", "export system item")
    cycle, boundary = num(item[2:6]), num(item[6:14])
    check(cycle == day["day"] and boundary == cycle * 86400, "daily boundary")
    header = (
        cycle,
        item[14:46],
        num(item[46:54]),
        item[54:86],
        num(item[86:94]),
        num(item[126:130]),
        num(item[130:134]),
        num(item[134:142]),
        item[142:174],
        num(item[174:178]),
    )
    rows = day["wallets"]
    wallets = tuple(raw(r["wallet"]) for r in rows)
    standings = tuple((raw(r["cid"]), r["tdh"], r["tdh"], 1) for r in rows)
    check(
        len(rows) == header[5] == header[6] == N
        and all(len(w) == 20 and any(w) for w in wallets)
        and sorted(set(wallets)) == list(wallets)
        and len({c for c, *_ in standings if len(c) == 32 and any(c)}) == N
        and sum(s[2] for s in standings) == header[7],
        "singleton wallet rows",
    )
    leaves = tuple(
        tagged("6529.TdhWalletLeaf.v1", word(num(w)), cid, word(t), word(t), word(1))
        for w, (cid, t, _, _) in zip(wallets, standings, strict=True)
    )
    levels = []
    while len(leaves) > 1:
        levels.append(leaves)
        leaves = tuple(
            node(a, b) for a, b in zip(leaves[::2], leaves[1::2], strict=True)
        )
    wallet_root = tagged("6529.TdhWalletRoot.v1", word(N), leaves[0])
    check(wallet_root == item[94:126], "wallet root")
    fields = (*header[:1], boundary, *header[1:5], wallet_root, *header[5:])
    cycle_root = tagged(
        "6529.TdhCycleRoot.v1",
        DAILY_NETWORK,
        *(word(k) if isinstance(k, int) else k for k in fields),
    )
    return Export(header, wallets, standings, tuple(levels), wallet_root, cycle_root)


def selected(states, slot):
    row = states[slot]
    domain, s = read(["bytes32", FIELDS], raw(row["state"]))
    block, state = point((raw(row["fieldsHash"]), s))
    check(
        domain == keccak(b"6529.State.v2")
        and row["slot"] == slot
        and hx(block) == row["root"]
        and hx(state) == row["stateRoot"]
        and s[2] == slot
        and s[4] == row["epoch"],
        "native state opening",
    )
    return s, block, state


def observed(states, slot):
    s, block, state = selected(states, slot)
    target = raw(states[slot + 16]["root"])
    final = (s[0], block, state, s[4], slot, s[2], s[3], s[1], s[16], s[11], target, 35)
    return (final, slot + 16, slot + 22, s[11]), s


def paired(rosters, facts, final, table):
    """Check the current roster columns and compare the preceding day's weights."""
    key = bytes.fromhex("0c29") + u(20767, 4)
    previous, current = rosters[-2:]
    record = decode(key, raw(facts[hx(key)]["value"]))
    entries = current["entries"]
    pairs = b"".join(raw(e["pubkey"]) + raw(e["account"]) for e in entries)
    flags = b"".join(
        u(e["weight"]) + u(e["first"] + 2 * e["active"], 1) for e in entries
    )
    check(
        record.day == current["day"] == 20767
        and record.activation_slot == 6048
        and record.schedule_root == final[16]
        and record.rule_version == final[1] == 20
        and record.roster_root == final[11] == raw(current["root"])
        and record.previous_root == raw(previous["root"])
        and record.count == len(entries) == N
        and keccak(pairs) == record.pairs_hash
        and keccak(flags) == record.weights_hash
        and record.w == current["w"] == table.header[7]
        and record.x == current["x"]
        and record.f == current["f"],
        "current roster columns",
    )
    for row, expected in ((previous, 32), (current, 0)):
        by_account = {raw(e["account"]): e["weight"] for e in row["entries"]}
        check(
            len(by_account) == N
            and all(
                s[2] - by_account[bytes(12) + w] == expected
                for w, s in zip(table.wallets, table.standings, strict=True)
            ),
            "cross-day comparison",
        )
    return {
        "planKey": hx(key),
        "pairs": hx(record.pairs_hash),
        "weights": hx(record.weights_hash),
        "previousW": previous["w"],
        "currentW": record.w,
    }


def history(folder):
    seal = json.loads(pinned(folder / "CLOSED.json", CLOSED))
    hashes = seal["sha256"]
    check(seal["lastSlot"] == 6096 and len(hashes) == 7225, "scope")
    loaded, families, groups = {}, set(), 0
    for name, digest in hashes.items():
        data = pinned(folder / name, digest)
        if name.startswith("history/open-"):
            proof = json.loads(data)
            groups += 1
            families.update(key[:6] for key in proof)
            if name == "history/open-6064.json":
                loaded[name] = proof
        elif name.endswith(".json") and not name.startswith("genesis/"):
            loaded[name] = json.loads(data)
    profile = loaded["profile.json"]
    states = loaded["history/states.json"]
    finals = loaded["history/finalizations.json"]
    facts = loaded["history/open-6064.json"]
    check(
        profile["fixture"]
        and not profile["actionIssued"]
        and len(states) == 6097
        and not any(t["hasUserTransactions"] for t in states[1:])
        and len(facts) == 38
        and groups == 1119,
        "expected closed synthetic source",
    )
    exports = {}
    for day in profile["syntheticDays"]:
        slot = day["slot"]
        if slot > seal["lastSlot"]:
            continue
        path = f"history/block-{slot}.ce"
        check(
            pinned(folder / path, hashes[path]).count(raw(day["systemItem"])) == 1,
            "scheduled export bytes missing from native frame",
        )
        export = daily(day)
        check(
            export.cycle_root == selected(states, slot)[0][8], "daily state commitment"
        )
        exports[slot] = export
    check(sorted(exports) == list(range(240, 6097, 288)), "export slots")
    table = exports[6000]
    (o, s), (_, prior) = observed(states, 6064), observed(states, 6024)
    check(
        table.cycle_root == s[8] == prior[8]
        and table.header[0] == 20766
        and hx(s[0]) == profile["network"]
        and hx(s[16]) == profile["scheduleRoot"]
        and hx(commitment(o)) == TARGET
        and {"at": 6080, "epoch": 758, "root": hx(o[0][1])} in finals,
        "V35 native selection",
    )
    report = {
        "closed": CLOSED,
        "profile": hashes["profile.json"],
        "members": len(hashes),
        "blocks": hashes["history/blocks.bin"],
        "groups": groups,
        "families": sorted(families),
        "facts": hashes["history/open-6064.json"],
        "exportDays": len(exports),
        "walletRoot": hx(table.wallet_root),
        "cycleRoot": hx(table.cycle_root),
        "ruleId": hx(table.header[1]),
        "network": hx(s[0]),
        "schedule": hx(s[16]),
        "cycle": table.header[0],
        "boundarySeconds": 86400 * table.header[0],
        "cutoffSeconds": table.header[4],
        "systemMs": selected(states, 6000)[0][3],
        "nativeMs": s[3],
        "root": hx(o[0][1]),
        "stateRoot": hx(o[0][2]),
        "observation": TARGET,
        "rosterComparison": paired(loaded["history/rosters.json"], facts, s, table),
    }
    return states, facts, {264: exports[240], 5736: exports[5712], 6064: table}, report


def profiles(receipts, states):
    comparison = json.loads(pinned(receipts / "comparison35-all.json", COMPARISON))
    check(comparison.keys() == RUNS.keys(), "V35 trial profiles")
    runs = {}
    for name, path in RUNS.items():
        summary = comparison[name]
        folder = receipts / path
        run = json.loads(pinned(folder / "run.json", summary["profile"]))
        rows = run["receipts"]
        names = [r["action"].split(".")[0] for r in rows[:14]]
        runtime = run["runtime"]
        modules = keccak(b"".join(raw(runtime[m]) for m in names[:13]))
        check(
            run["version"] == 35
            and names[-1] == "R20Medium"
            and rows[13]["contract"] == CONTROLLER
            and runtime[names[-1]] == CONTROLLER_CODE
            and hx(modules) == MODULES
            and len(rows) == summary["receipts"]
            and [p["to"] for p in run["publications"]] == summary["publication"],
            "V35 profile pins",
        )
        for row in rows:
            payload(folder, row)
        for frame in run["frontiers"]:
            slot = frame["slot"]
            check(
                frame["root"] == states[slot]["root"]
                and frame["target"] == states[slot + 16]["root"]
                and frame["support"] == states[slot + 22]["root"],
                "V35 frontier",
            )
        for pub in run["publications"]:
            o, _ = observed(states, pub["to"])
            check(
                pub["root"] == hx(o[0][1]) and pub["commitment"] == hx(commitment(o)),
                "V35 observation",
            )
        check(run["publications"][-1]["commitment"] == TARGET, "different terminal")
        runs[name] = run
    return runs, {
        k: {j: v[j] for j in ("profile", "publication", "receipts")}
        for k, v in comparison.items()
    }
