"""Cross-check the signed runs, code pins and storage layout. No RPC."""

import json
import sys
from hashlib import sha256

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check

from .build import BASE, MODULES, PIN, WORK, artpath, load, reserve
from .run import NAME, REF

BUILDS = {
    "first": "89e752fa34bd77c1df53d63a7799f7864268ac3024aa38b5dbeb630f119768ee",
    "small": "7b1782b66c7b9ea7f5ad2137c0cfa68df271944567b9617028b21994f97fc724",
}


def manifest(path, digest):
    rows = json.loads(load(path / "sizes.json", digest))
    out = path / "work/foundry-out"

    def art(k):
        return json.loads(artpath(out, k).read_bytes())

    old = json.loads(
        (BASE / "fast/work/foundry-out/R20Medium.sol/R20Medium.json").read_bytes()
    )

    def abi(a):
        return {
            (r["type"], r["name"], tuple(p["type"] for p in r["inputs"]))
            for r in a["abi"]
            if r["type"] in ("event", "function")
        }

    check(abi(old) <= abi(art(NAME)), "external methods or events changed")
    reference = art(NAME)["storageLayout"]

    def schema(layout):
        return [
            (k["label"], k["slot"], k["offset"], k["type"]) for k in layout["storage"]
        ]

    def structure(value):
        # solc repeats the compiling contract's own name on every struct member.
        if isinstance(value, dict):
            return {k: structure(v) for k, v in value.items() if k != "contract"}
        if isinstance(value, list):
            return [structure(v) for v in value]
        return value

    for key in ("Tables", "Checks", "Sign", "Window"):
        other = art(key)["storageLayout"]
        check(
            schema(other) == schema(reference)
            and structure(other["types"]) == structure(reference["types"]),
            "storage " + key,
        )
    for key in (*MODULES, NAME):
        obj = art(key)
        for method, label in [("bytecode", "creation"), ("deployedBytecode", "digest")]:
            check(
                keccak(bytes.fromhex(obj[method]["object"][2:])).hex()
                == rows[key][label],
                "bytecode " + key,
            )
    return rows


def checked_report(directory):
    data = (directory / "run.json").read_bytes()
    report = json.loads(data)
    profile = report["profile"]
    old = json.loads(load(BASE / (profile + "-26.json"), REF[profile]))
    check(report["sourceSha256"] == REF[profile], "different baseline")
    txs = report["receipts"]
    calls = [t for t in txs if t["to"] and t["action"] != NAME + ".stage"]
    check(
        len(report["history"]) == 23
        and report.get("eligibility") == old.get("eligibility"),
        "history length",
    )
    for a, b in zip(old["history"], report["history"], strict=True):
        check(
            dict(a, observed=b["observed"]) == b
            and ((a["observed"] == b["observed"]) == (report["version"] == 26)),
            "claim",
        )
    for a, b in zip(old["receipts"][4:], calls, strict=True):
        for k in (
            "action",
            "seat",
            "preview",
            "refused",
            "accepted",
            "size",
            "calldata",
        ):
            check(a[k] == b[k], "delivery " + k)
    for t in txs:
        body = load(directory / t["dataFile"], t["sha256"])
        check(
            len(body) == t["size"] <= 125000
            and "0x" + keccak(body).hex() == t["calldata"]
            and t["gas"] <= 16_000_000,
            "receipt",
        )
    return report, sha256(data).hexdigest()


def floor_26(report, directory):
    # Only count unequivocally nonzero identity words. Exclude array lengths,
    # weights, metadata, flags, permutation, initializer and execution.
    row = next(
        t
        for t in report["receipts"]
        if t["action"] == NAME + ".install" and t["accepted"]
    )
    wire = load(directory / row["dataFile"], row["sha256"])
    day, entries = decode(
        ["uint32", "(bytes32,bool,bool,bytes32,bytes,bytes,uint64)[]"], wire[4:]
    )
    check(day == 20746 and len(entries) == 64, "initial installation")
    zero = bytes(32)
    for account, _, _, kid, _, affine, _ in entries:
        key = bytes(16) + affine[:48] + bytes(16) + affine[48:]
        check(
            len(affine) == 96
            and all(
                k != zero
                for k in (account, kid, key[:32], key[32:64], key[64:96], key[96:])
            ),
            "nonzero identity words",
        )
    sizes = json.loads(load(BASE / "summary.json", PIN))["64e"]["templates"]
    n = lambda name: sizes[name]["sizes"][-1]
    floors = {
        "body": 1530 * (120 + n("R20Body")),
        "combined": 1530 * (240 + n(NAME) + n("R20Evidence")),
        "installation": 1530 * 64 * (7 * len(entries)),
    }
    check(min(floors.values()) > 16_000_000, "V26 lower bound")
    return floors


def group(rows, mode):
    def cost(records):
        values = [r[mode] for r in records]
        return {
            "count": len(values),
            "gas": sum(values),
            "peak": max(values, default=0),
            "size": sum(r["size"] for r in records),
        }

    groups = {}
    for row in rows:
        method = row["action"].split(".")[1] if row["accepted"] else "refused"
        groups.setdefault(method, []).append(row)
        if row["accepted"]:
            groups.setdefault("total", []).append(row)
    return {method: cost(values) for method, values in groups.items()}


def independent(folder, report, source):
    data = (folder / "result.json").read_bytes()
    e = json.loads(data)
    check(
        e["source"] == source
        and e["program"] == "16898000911c1e3caa57be08509536c10ae92d3e",
        "meter source",
    )
    rows = []
    for tx, bill in zip(report["receipts"], e["calls"], strict=True):
        check(
            tx["calldata"] == bill["inputKeccak"]
            and tx["timestamp"] == bill["timestamp"]
            and tx["sender"] == bill["origin"]
            and tx["nonce"] == bill["nonce"]
            and tx["logsHash"] == bill["logsKeccak"]
            and tx["returnHash"] == bill["returnHash"]
            and tx["refused"] == bill["refused"]
            and not bill["mockValueWei"]
            and (tx["contract"] or tx["to"]) == bill["to"],
            "different call",
        )
        state = 1530 * (
            120 * bill["newAccounts"] + bill["runtimeBytes"] + 64 * bill["newSlots"]
        )
        check(
            state == bill["stateGas"]
            and state + bill["executionBeforeFloor"] == bill["preRefund"]
            and bill["preRefund"] <= bill["gasLimit"] == 16_000_000
            and bill["gasUsed"]
            == max(bill["preRefund"] - bill["refund"], bill["calldataFloor"]),
            "meter arithmetic",
        )
        rows.append(dict(tx, amsterdam=bill["gasUsed"]))
    return {"sha256": sha256(data).hexdigest(), "costs": group(rows, "amsterdam")}


def main(path, price):
    reserve()
    manifests = {k: manifest(WORK / k, v) for k, v in BUILDS.items()}
    result = {}
    profiles = {}
    for name in ("old", "test1", "full16", "reuse8", "full8", "case-turn"):
        report, digest = checked_report(WORK / name)
        record = {
            "sha256": digest,
            "profile": report["profile"],
            "prague": group(report["receipts"], "gas"),
        }
        if name == "old":
            record["stateGasLowerBound"] = floor_26(report, WORK / name)
        else:
            meta = manifests["small" if name == "case-turn" else "first"]
            check(
                report["runtime"] == {k: "0x" + v["digest"] for k, v in meta.items()},
                "pinned bytecode",
            )
            check(record["prague"]["stage"]["count"] == 2, "page count")
            profiles[name] = report
        if name in price:
            record["amsterdam"] = independent(WORK / price[name], report, digest)
        result[name] = record
        print(name, record["prague"]["total"], record["prague"]["advance"]["peak"])
    for a, b in (("test1", "full16"), ("reuse8", "full8")):
        for k in ("history", "eligibility", "runtime"):
            check(profiles[a][k] == profiles[b][k], "changed signed result")
    text = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    check(path.parent.resolve() == WORK, "output directory")
    with path.open("xb") as out:
        out.write(text)
    print("summary", sha256(text).hexdigest())


if __name__ == "__main__":
    main(
        WORK / sys.argv[1],
        {} if len(sys.argv) == 2 else {"test1": sys.argv[2], "case-turn": sys.argv[3]},
    )
