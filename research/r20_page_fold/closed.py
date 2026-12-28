"""Replay both sealed 1,024-member controllers and inspect the final storage words."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import sleep

import rlp
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_directory.check import read
from tools.r19.daily_cost import chain

from .build import HERE, V38, budget
from .check import hx
from .reference import FIRST, vectors, word

PINS = {
    38: (V38[1024], "7299c5c2b0eaeef89edfa98b44b516619a7b203d063c577105f51cc01b83aa36"),
    39: (
        "5b4d6c3611f975bb4f2b3679145fe0fda776ecaccf9434820871dd9dda57c100",
        "4eef0c3f531b37f64bce78923072110d2da113861614ed3eb14a9c7e71fb57c4",
    ),
}


def execute(rpc, base, version, days, pairs):
    b, s = PINS[version]
    build = json.loads(read(base / "c1024/build.json", b))
    folder = base / "direct1024"
    summary = json.loads(read(folder / "summary.json", s))
    check(
        summary["build"] == build
        and build["version"] == version
        and build["seats"] == 1024,
        "build",
    )
    folder /= "reuse"
    doc = json.loads(read(folder / "run.json", summary["cases"]["reuse"]["receipts"]))
    actors = rpc("eth_accounts")
    next_block = 1
    log = []
    directory = None
    host = None
    digest = keccak(pairs)
    for r in doc["receipts"]:
        number = r["number"]
        check(type(number) is int and r["dataFile"] == str(number) + ".bin", "number")
        raw = read(folder / r["dataFile"], r["sha256"])
        check(
            hx(keccak(raw)) == r["calldata"] and len(raw) == r["size"] <= 125000,
            "operand",
        )
        sender = r["sender"]
        check(
            actors[r["seat"]] == sender
            and int(rpc("eth_getTransactionCount", sender, "latest"), 16) == r["nonce"],
            "actor",
        )
        while next_block < number:
            rpc("evm_setNextBlockTimestamp", r["timestamp"])
            rpc("evm_mine")
            next_block += 1
        rpc("evm_setNextBlockTimestamp", r["timestamp"])
        tx = dict(gas=hex(16_000_000), value="0x0", data=hx(raw), **{"from": sender})
        if r["to"]:
            check(host is not None and host == r["to"], "lab host")
            tx["to"] = host
        if not r["accepted"]:
            error = keccak(r["refused"].encode())[:4]
            check(hx(keccak(error)) == r["returnHash"], "refusal digest")
            rpc("eth_call", tx, "latest", expected_error=hx(error))
        txid = rpc("eth_sendTransaction", tx)
        for _ in range(100):
            receipt = rpc("eth_getTransactionReceipt", txid)
            if receipt is not None:
                break
            sleep(0.01)
        check(
            receipt is not None
            and int(receipt["status"], 16) == int(r["accepted"])
            and int(receipt["gasUsed"], 16) == r["gas"]
            and int(receipt["blockNumber"], 16) == number
            and receipt["contractAddress"] == r["contract"],
            f"receipt {number}",
        )
        check(
            int(rpc("eth_getBlockByNumber", "latest", False)["timestamp"], 16)
            == r["timestamp"],
            "clock",
        )
        fields = [
            [
                bytes.fromhex(e["address"][2:]),
                [bytes.fromhex(t[2:]) for t in e["topics"]],
                bytes.fromhex(e["data"][2:]),
            ]
            for e in receipt["logs"]
        ]
        check(hx(keccak(rlp.encode(fields))) == r["logsHash"], "event hash")
        next_block += 1
        if r["action"] == "R20Medium.constructor":
            host = r["contract"]
        if r["action"] == "R20Medium.register" and r["accepted"]:
            (event,) = receipt["logs"]
            check(
                event["topics"][:2]
                == [hx(keccak(b"Registered(bytes32,address)")), hx(digest)],
                "register",
            )
            directory = int(event["topics"][2], 16)
        log.append(
            [r[k] for k in ("number", "action", "accepted", "gas", "sha256", "refused")]
        )
    check(host and directory, "setup")

    def slot(i):
        return int(rpc("eth_getStorageAt", host, hex(i), "latest"), 16)

    def base_slot(k, m):
        return int.from_bytes(keccak(word(k) + word(m)), "big")

    check(slot(base_slot(int.from_bytes(digest, "big"), 48)) == directory, "book")
    words = []
    for i, d in enumerate(days):
        auth = slot(base_slot(d.day, 24))
        stored = [slot(base_slot(d.day, 25) + j) for j in range(5)]
        borrowed = FIRST + 19 if i >= 20 else 0
        check(
            word(auth) == d.root
            and stored
            == [
                auth,
                d.w | (d.x << 64) | (d.f << 128) | (d.n << 192) | (borrowed << 208),
                int.from_bytes(digest, "big"),
                directory,
                int.from_bytes(keccak(d.rows), "big"),
            ],
            "day " + str(i),
        )
        words.extend([auth, *stored])
    for i in [*range(1, 24), *range(27, 46)]:
        if i in (35, 44):
            check(slot(i) == version, "declared version")
        else:
            words.append(slot(i))
    latest = bytes.fromhex(
        rpc("eth_call", {"to": host, "data": hx(keccak(b"latest()")[:4])}, "latest")[2:]
    )
    check(
        len(latest) == 12 * 32
        and slot(45) == 6086
        and latest[-32:] == word(version)
        and latest[128:192] == word(6064) * 2
        and latest[288:320] == days[-1].root,
        "published fields",
    )
    saved = word(slot(base_slot(int.from_bytes(latest[32:64], "big"), 0)))
    check(
        saved == keccak(latest + word(6080) + word(slot(45)) + days[-1].root),
        "stored observation",
    )
    return {
        "calls": log,
        "words": [word(t).hex() for t in words],
        "latest": latest[:-32].hex(),
        "observation": saved.hex(),
    }


def compare_runs(base38, base39, calls, work):
    check(
        all(
            not work.is_relative_to(tree.resolve())
            for tree in [HERE.parents[1], base38, base39, calls]
        ),
        "separate work",
    )
    work.mkdir()
    budget(work)
    _, pairs, days = vectors(calls, 1024)
    results = []
    for version, base in ((38, base38), (39, base39)):
        with chain(timestamp=1792454400) as rpc:
            result = execute(rpc, base, version, days, pairs)
        (work / f"{version}.json").write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf8"
        )
        results.append(result)
    a, b = results
    check(
        a["words"] == b["words"]
        and a["latest"] == b["latest"]
        and a["observation"] != b["observation"],
        "final published state",
    )
    for x, y in zip(a["calls"], b["calls"], strict=True):
        check(x[:3] == y[:3] and x[5] == y[5], "outcome")
        if not x[1].endswith(".constructor"):
            check(x[4] == y[4], "same evidence")

    def totals(items):
        installs = [r[3] for r in items if r[2] and r[1] == "R20Medium.install"]
        return {
            "all": len(items),
            "accepted": sum(r[2] for r in items),
            "install20": sum(installs),
            "genesis": installs[0],
            "other19": sum(installs[1:]),
            "publish": sum(r[3] for r in items if r[2] and r[1] == "R20Medium.catchUp"),
        }

    report = {
        "observations": [x["observation"] for x in results],
        "words": len(a["words"]),
        "stateSha256": sha256(bytes.fromhex("".join(a["words"]))).hexdigest(),
        "latestSha256": sha256(bytes.fromhex(a["latest"])).hexdigest(),
        "v38": totals(a["calls"]),
        "v39": totals(b["calls"]),
    }
    print(report)
    (work / "closed.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    budget(work)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ["v38", "v39", "calls", "work"]:
        p.add_argument(key, type=Path)
    args = p.parse_args()
    compare_runs(args.v38, args.v39, args.calls, args.work.resolve())
