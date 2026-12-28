"""Export synthetic roster openings from the stock 30-second Validator rules.

Run from the bridge root with a local Validator repository and a fresh private
work directory. The original git archive and binary are retained. This tool
uses no RPC, real key material, signing, registry or accepted chain history.
"""

import argparse
import json
import os
import subprocess
import tarfile
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from checked_schedule.run_native_history import STOCK_VALIDATOR
from reader.codec import check

NAME = "stock_population"
SIZES = (6, 7, 32, 128, 512, 1000, 1601, 2000, 4096)
SOURCE = Path(__file__).with_suffix(".rs")
MANIFEST = f"""[package]
name = "{NAME}"
version = "0.0.0"
edition = "2021"
publish = false

[dependencies]
blst = {{ version = "=0.3.17", features = ["portable"] }}
chain-exec = {{ path = "../chain-exec" }}
chain-tx = {{ path = "../chain-tx" }}
serde_json = "=1.0.157"
"""
LOCK = f"""
[[package]]
name = "{NAME}"
version = "0.0.0"
dependencies = [
 "blst",
 "chain-exec",
 "chain-tx",
 "serde_json",
]
"""


def environment(work):
    return dict(
        os.environ,
        GIT_ALLOW_PROTOCOL="file",
        GIT_TERMINAL_PROMPT="0",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_NO_LAZY_FETCH="1",
        CARGO_NET_OFFLINE="true",
        CARGO_TARGET_DIR=str(work / "target"),
        CARGO_INCREMENTAL="0",
        RUSTUP_AUTO_INSTALL="0",
        TEMP=str(work),
        TMP=str(work),
        TMPDIR=str(work),
    )


def archive(validator, work):
    work.mkdir(parents=True)
    target = work / "validator.tar"
    subprocess.run(
        ["git", "archive", "--format=tar", f"--output={target}", STOCK_VALIDATOR],
        cwd=validator,
        env=environment(work),
        stdin=subprocess.DEVNULL,
        check=True,
    )
    with tarfile.open(target) as files:
        files.extractall(work / "validator", filter="data")


def build(work):
    client = work / "validator"
    package = client / "crates" / NAME
    (package / "src").mkdir(parents=True)
    (package / "Cargo.toml").write_bytes(MANIFEST.encode())
    (package / "src" / "main.rs").write_bytes(SOURCE.read_bytes())
    with (client / "Cargo.lock").open("ab") as out:
        out.write(LOCK.encode())
    subprocess.run(
        ["cargo", "+1.96.0", "build", "--release", "--locked", "--offline", "-j", "2", "-p", NAME],
        cwd=client,
        env=environment(work),
        stdin=subprocess.DEVNULL,
        check=True,
    )
    return work / "target" / "release" / (NAME + (".exe" if os.name == "nt" else ""))


def hx(value):
    return "0x" + value.hex()


def words(name, *items):
    return keccak(("6529." + name + ".v1").encode()) + b"".join(
        x if isinstance(x, bytes) else x.to_bytes(32, "big") for x in items
    )


def digest(name, *items):
    return keccak(words(name, *items))


def unpack(packed, n):
    check(len(packed) == n * 73, "different entry count")
    keys = []
    flags = {}
    for i in range(0, len(packed), 73):
        key, account = packed[i : i + 32], packed[i + 32 : i + 64]
        weight = int.from_bytes(packed[i + 64 : i + 72], "big")
        state = packed[i + 72]
        check(not keys or keys[-1][0] < key, "positions must be in key ID order")
        check(
            weight > 0 and state in (0, 1, 2) and flags.setdefault(account, state) == state,
            "different state among account slices or invalid entry",
        )
        keys.append((key, account, weight, state))
    check(len(flags) < n and set(flags.values()) == {0, 1, 2}, "missing account or flag coverage")
    return keys


def tree(entries):
    levels = [
        [
            (digest("ChainRosterLeaf", key, account, weight, state & 1, state >> 1), weight)
            for key, account, weight, state in entries
        ]
    ]
    while len(levels[-1]) > 1:
        level = levels[-1]
        pairs = zip(level[:-1:2], level[1::2], strict=True)
        parents = [(digest("MerkleSumNode", x, w, y, v), w + v) for (x, w), (y, v) in pairs]
        if len(level) % 2:
            parents.append(level[-1])
        levels.append(parents)
    return levels


def verify_position(position, entries, levels):
    i = position["index"]
    check(0 <= i < len(entries), "index outside roster")
    key, account, weight, state = entries[i]
    path = []
    before = 0
    for level, nodes in enumerate(levels[:-1]):
        peer = (i >> level) ^ 1
        if peer < len(nodes):
            node, total = nodes[peer]
            left = peer % 2 == 0
            if left:
                before += total
            path.append(dict(level=level, left=left, hash=hx(node), sum=total))
    check(
        position
        == dict(
            index=i,
            keyId=hx(key),
            account=hx(account),
            weight=weight,
            first=state == 1,
            active=state == 2,
            leaf=hx(levels[0][i][0]),
            before=before,
            endExclusive=before + weight,
            siblings=path,
        ),
        "different weighted position",
    )


def draws(row, entries, positions):
    n = len(entries)
    network = keccak(b"6529.RosterCostTest.network")
    mix = bytes([41]) * 32
    epoch, first = 401, 3208
    seed = digest("ChainCommittees", network, epoch, mix)
    k = (n + 1599) // 1600
    check(
        row["epoch"] == epoch
        and row["firstSlot"] == first
        and row["network"] == hx(network)
        and row["mix"] == hx(mix)
        and row["seed"] == hx(seed)
        and row["k"] == k
        and row["slotMs"] == 30000
        and row["slotsPerEpoch"] == 8,
        "different epoch inputs",
    )
    perm = list(range(n))
    for m in range(n - 1):
        if m % 4 == 0:
            block = digest("ChainShuffle", seed, m // 4)
        offset = (m % 4) * 8
        i = n - 1 - m
        j = int.from_bytes(block[offset : offset + 8], "big") % (i + 1)
        perm[i], perm[j] = perm[j], perm[i]
    total = 8 * k
    cuts = [perm[n * q // total : n * (q + 1) // total] for q in range(total)]
    check(row["committees"] == [cuts[i : i + k] for i in range(0, total, k)], "different committee draw")
    check(len(row["proposers"]) == 8, "incomplete proposer draw")
    for slot, p in enumerate(row["proposers"], first):
        h = digest("ChainProposer", network, slot, mix)
        draw = int.from_bytes(h, "big") % row["w"]
        check(p["index"] in positions, "missing proposer position")
        at = positions[p["index"]]
        check(
            at["before"] <= draw < at["endExclusive"]
            and p
            == dict(
                slot=slot,
                draw=draw,
                index=at["index"],
                offset=draw - at["before"],
                hash=hx(h),
                keyId=at["keyId"],
                before=at["before"],
                weight=at["weight"],
            ),
            "different proposer draw",
        )


def validate(row, n):
    check(row["keys"] == n and n in SIZES and row["day"] == 20747 and row["flags"] == 0, "different profile")
    packed = bytes.fromhex(row["packed"].removeprefix("0x"))
    check(row["packed"] == hx(packed), "noncanonical packed list")
    entries = unpack(packed, n)
    levels = tree(entries)
    top, w = levels[-1][0]
    x = sum(weight for _, _, weight, state in entries if state == 2)
    f = sum(weight for _, _, weight, state in entries if state == 1)
    check(
        (w, x, f) == (row["w"], row["x"], row["f"])
        and row["top"] == hx(top)
        and row["accounts"] == len({e[1] for e in entries}),
        "different totals",
    )
    preimage = words("ChainRosterRoot", row["day"], n, top, w, x, f)
    check(row["root"] == hx(keccak(preimage)) and row["rootPreimage"] == hx(preimage), "different root")
    check(row["minimumVote"] == max(2 * x, w - f) // 3 + 1 <= x, "different native justification threshold")
    selected = {p["index"]: p for p in row["positions"]}
    check(
        len(selected) == len(row["positions"]) and {0, n // 2, n - 1} <= selected.keys(), "missing position"
    )
    for p in selected.values():
        verify_position(p, entries, levels)
    draws(row, entries, selected)
    return packed


def write(path, value):
    data = (json.dumps(value, separators=(",", ":"), sort_keys=True) + "\n").encode()
    with path.open("xb") as out:
        out.write(data)
    return sha256(data).hexdigest()


def export(exe, work):
    result = subprocess.run(
        [exe], env=environment(exe.parent), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, check=True
    )
    rows = []
    for n, line in zip(SIZES, result.stdout.splitlines(), strict=True):
        row = json.loads(line)
        raw = validate(row, n)
        row["packedSha256"] = sha256(raw).hexdigest()
        rows.append((n, row, raw))
    dest = work / "export"
    dest.mkdir()
    (dest / "positions").mkdir()
    outputs = {}
    for n, row, raw in rows:
        pos = {key: row[key] for key in ("day", "keys", "root", "top", "w", "x", "f", "positions")}
        weights = write(dest / "positions" / f"{n}.json", pos)
        del row["positions"]
        digest = write(dest / f"{n}.json", row)
        with (dest / f"{n}.bin").open("xb") as out:
            out.write(raw)
        outputs[n] = dict(
            root=row["root"], jsonSha256=digest, positionsSha256=weights, packedSha256=row["packedSha256"]
        )
        print(n, row["root"], row["w"], row["x"], row["f"], row["minimumVote"])
    return outputs


def execute(validator, work):
    build_dir = work / "build"
    archive(validator, build_dir)
    exe = build(build_dir)
    evidence(work, exe)


def evidence(work, exe):
    outputs = export(exe, work)
    info = dict(
        validator=STOCK_VALIDATOR,
        outputs=outputs,
        synthetic=True,
        archiveSha256=sha256((work / "build" / "validator.tar").read_bytes()).hexdigest(),
        sourceSha256=sha256(SOURCE.read_bytes()).hexdigest(),
        binarySha256=sha256(exe.read_bytes()).hexdigest(),
        manifestSha256=sha256(MANIFEST.encode() + LOCK.encode()).hexdigest(),
    )
    print("report", write(work / "provenance.json", info))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("validator", type=Path, help="local clone containing the stock Validator commit")
    parser.add_argument("work", type=Path, help="fresh private directory for source, build and export")
    args = parser.parse_args()
    execute(args.validator.resolve(strict=True), args.work.resolve())


if __name__ == "__main__":
    main()
