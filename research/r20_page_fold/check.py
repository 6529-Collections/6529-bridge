"""Prague comparison of list installation only, using the same test harness twice."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from time import sleep

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.daily_cost import chain

from .build import HERE, budget, compile_both
from .reference import FIRST, identities, order, tails, vectors, word

WRONG = keccak(b"WrongRoster()")[:4]
MISSING = keccak(b"MissingPage()")[:4]
OVER = keccak(b"Panic(uint256)")[:4] + word(17)
STAGE = "stage(bytes)"
REGISTER = "register(bytes,bytes)"
INSTALL = "install(uint32,bytes32,bytes)"


def hx(b):
    return "0x" + b.hex()


def calldata(sig, args):
    return keccak(sig.encode())[:4] + encode(sig[:-1].split("(")[1].split(","), args)


def measure(rpc, code, pages, pairs, cases):
    actors = rpc("eth_accounts")
    met = None
    txs = []
    dirs = {}
    results = []

    def send(name, data, error=None):
        tx = dict(
            gas=hex(16_000_000),
            value="0x0",
            data=hx(data),
            **{"from": actors[(len(txs) + 1) % 3]},
        )
        if met:
            tx["to"] = met
        if error is not None:
            rpc("eth_call", tx, "latest", expected_error=hx(error))
        check(len(data) <= 125000, "input bound")
        txid = rpc("eth_sendTransaction", tx)
        for _ in range(100):
            r = rpc("eth_getTransactionReceipt", txid)
            if r is not None:
                break
            sleep(0.01)
        check(
            r is not None and int(r["status"], 16) == int(error is None),
            name + " receipt",
        )
        gas = int(r["gasUsed"], 16)
        check(gas <= 16_000_000 and (error is None or not r["logs"]), "receipt limit")
        txs.append(
            {
                "name": name,
                "bytes": len(data),
                "sha256": sha256(data).hexdigest(),
                "error": hx(error) if error else None,
                "gas": gas,
            }
        )
        return r

    def storage(day):
        key = int.from_bytes(keccak(word(day) + word(2)), "big")
        return [
            int(rpc("eth_getStorageAt", met, hex(key + i), "latest"), 16)
            for i in range(5)
        ]

    def register(entries):
        digest = keccak(entries)
        receipt = send(
            "register", calldata(REGISTER, (entries, order(identities(entries))))
        )
        (event,) = receipt["logs"]
        check(
            event["topics"][:2]
            == [hx(keccak(b"Registered(bytes32,address)")), hx(digest)],
            "registered directory",
        )
        dirs[digest] = int(event["topics"][2], 16)

    def reject(name, day, digest, rows, error=WRONG):
        before = storage(day)
        send(name, calldata(INSTALL, (day, digest, rows)), error)
        check(before == storage(day), name + " unchanged")

    create = send(
        "Meter",
        code + encode(["uint32", "bytes32[]"], [FIRST, [d.root for d in cases]]),
    )
    met = create["contractAddress"]
    rows = cases[0].rows
    digest = keccak(pairs)
    reject("missing", FIRST, digest, rows, MISSING)
    for page in pages:
        send("stage", calldata(STAGE, (page,)))
    send("page33", calldata(STAGE, (pages[0] + pages[1][:176],)), WRONG)
    send("register1025", calldata(REGISTER, (bytes(80 * 1025), bytes(2 * 1025))), WRONG)
    register(pairs)
    reject("unknownDay", FIRST - 1, digest, rows)

    def repeated(weight, flag):
        return (weight.to_bytes(8, "big") + bytes([flag])) * (len(rows) // 9)

    for name, bad in [
        ("short", rows[:-1]),
        ("empty", b""),
        ("1025", bytes(9 * 1025)),
        ("wrongCount", rows[9:]),
        ("zeroW", bytes(len(rows))),
        ("flag3", rows[:-1] + bytes([3])),
        ("flag255", rows[:-1] + bytes([255])),
        ("activeToFirst", rows[:-1] + bytes([1])),
        ("weight", rows[:-2] + bytes([rows[-2] ^ 1, rows[-1]])),
        ("wrongDay", cases[1].rows),
    ]:
        reject(name, FIRST, digest, bad)
    for flag in range(3):
        reject("overflow" + str(flag), FIRST, digest, repeated(2**64 - 1, flag), OVER)
    # Stage one valid alternative account binding with identical weight and key.
    changed = bytearray(pages[0])
    changed[79] ^= 1
    send("changedPage", calldata(STAGE, (bytes(changed),)))
    changedPairs = bytes(changed[:80]) + pairs[80:]
    register(changedPairs)
    reject("changedAccount", FIRST, keccak(changedPairs), rows)

    for d in cases:
        prefix = pairs[: 80 * d.n]
        key = keccak(prefix)
        if key not in dirs:
            count = d.n % 32
            if count:
                send("tail", calldata(STAGE, (pages[d.n // 32][: count * 176],)))
            register(prefix)
        check(storage(d.day) == [0] * 5, "empty before")
        send("install", calldata(INSTALL, (d.day, key, d.rows)))
        slots = storage(d.day)
        check(
            slots
            == [
                int.from_bytes(d.root, "big"),
                d.w | (d.x << 64) | (d.f << 128) | (d.n << 192),
                int.from_bytes(key, "big"),
                dirs[key],
                int.from_bytes(keccak(d.rows), "big"),
            ],
            "five day slots",
        )
        results.append(
            {
                "day": d.day,
                "n": d.n,
                "w": d.w,
                "x": d.x,
                "f": d.f,
                "root": d.root.hex(),
                "storage": sha256(b"".join(map(word, slots))).hexdigest(),
                "gas": txs[-1]["gas"],
                "size": txs[-1]["bytes"],
            }
        )
        if d.day == FIRST:
            reject("repeat", d.day, key, d.rows)
    return {"records": results, "calls": txs}


def compare(work, n, meters, data):
    pages, pairs, days = data
    cases = days + (tails(pairs) if n == 1024 else [])
    outputs = []
    for k, meter in enumerate(meters):
        with chain(timestamp=1792454400) as rpc:
            out = measure(rpc, meter, pages, pairs, cases)
        (work / f"calls-{n}-{k}.json").write_text(
            json.dumps(out, indent=2) + "\n", encoding="utf8"
        )
        outputs.append(out)
    left, right = outputs

    def no_gas(rows):
        return [{k: v for k, v in row.items() if k != "gas"} for row in rows]

    check(
        no_gas(left["calls"][1:]) == no_gas(right["calls"][1:]),
        "same calldata and refusals",
    )
    check(no_gas(left["records"]) == no_gas(right["records"]), "same state")

    def totals(start, stop):
        return [
            sum(d["gas"] for d in result["records"][start:stop]) for result in outputs
        ]

    def rec(name):
        return sum(1 for r in left["calls"] if r[name])

    return {
        "install20": totals(0, 20),
        "twoFullOpenings": totals(20, 22),
        "roots": [d.root.hex() for d in days],
        "synthetic": [d.n for d in cases[22:]],
        "controls": rec("error"),
        "states": sha256(
            json.dumps(no_gas(left["records"]), sort_keys=True).encode()
        ).hexdigest(),
        "calls": [
            sha256(json.dumps(x, sort_keys=True).encode()).hexdigest() for x in outputs
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("v38", type=Path)
    p.add_argument("calls", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    work = args.output.resolve()
    check(
        all(
            not work.is_relative_to(tree.resolve())
            for tree in [HERE.parents[1], args.v38, args.calls]
        ),
        "fresh separate output",
    )
    work.mkdir()
    budget(work)
    data = {n: vectors(args.calls, n) for n in (256, 1024)}
    meters, report = compile_both(args.v38, work)
    for n, fixture in data.items():
        report[str(n)] = compare(work, n, meters, fixture)
        print(
            n,
            report[str(n)]["install20"],
            report[str(n)]["twoFullOpenings"],
            flush=True,
        )
    (work / "report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    budget(work)


if __name__ == "__main__":
    main()
