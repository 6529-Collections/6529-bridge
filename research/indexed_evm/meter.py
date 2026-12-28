"""Measure each input on a fresh local Prague chain. No external endpoint."""

import time
from hashlib import sha256

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.daily_cost import chain

MAX = 54


def data(name, types="", *values):
    sig = name + "(" + types + ")"
    return keccak(sig.encode())[:4] + encode(types.split(",") if types else [], values)


def measure(case, creation, init):
    m, hashes, order, slots, pin = case
    n = m["keys"]
    code = creation + encode(
        ["bytes", "bytes32", "bytes32", "bytes32", "uint256"],
        [
            init,
            bytes.fromhex(m["roster"]),
            bytes.fromhex(m["grantPin"]),
            keccak(order),
            m["omitted"]["index"],
        ],
    )
    records = []
    controls = []
    with chain() as rpc:
        sender = rpc("eth_accounts")[0]
        target = None

        def tx(raw):
            call = {"data": "0x" + raw.hex(), "from": sender, "gas": hex(16_000_000)}
            if target:
                call["to"] = target
            return call

        def send(action, raw, **extra):
            check(len(raw) <= 130_000, "input exceeds test limit")
            tid = rpc("eth_sendTransaction", tx(raw))
            for _ in range(500):
                r = rpc("eth_getTransactionReceipt", tid)
                if r:
                    break
                time.sleep(0.01)
            check(
                r
                and r["status"] == "0x1"
                and r["transactionHash"] == tid
                and r["from"] == sender,
                f"failed local {action}",
            )
            block = rpc("eth_getBlockByNumber", r["blockNumber"], False)
            check(
                block["hash"] == r["blockHash"]
                and block["transactions"] == [tid]
                and int(block["gasLimit"], 16) == 30_000_000,
                "local block mismatch",
            )
            check(r["to"] == target, "different local target")
            nz = len(raw) - raw.count(0)
            floor = 21000 + 10 * (len(raw) + 3 * nz)
            gas = int(r["gasUsed"], 16)
            check(floor <= gas <= 16_000_000, "gas outside test bounds")
            records.append(
                dict(
                    action=action,
                    gas=gas,
                    size=len(raw),
                    nonzero=nz,
                    floor=floor,
                    inputSha256=sha256(raw).hexdigest(),
                    block=int(r["blockNumber"], 16),
                    **extra,
                )
            )
            return r["contractAddress"]

        def read(raw, kind):
            return decode(
                [kind], bytes.fromhex(rpc("eth_call", tx(raw), "latest")[2:])
            )[0]

        def refused(label, raw, error=""):
            expected = "0x" + (keccak(error.encode())[:4].hex() if error else "")
            check(
                rpc("eth_call", tx(raw), "latest", expected_error=expected),
                f"failed control {label}",
            )
            controls.append(label)

        def flip(blob, index):
            return blob[:index] + bytes([blob[index] ^ 1]) + blob[index + 1 :]

        target = send("create", code)
        check(target, "missing meter")
        if n == 4096:
            for j in range(3):
                send("stage", data("stage", "bytes", hashes[:19200]), chunk=j)
                hashes = hashes[19200:]
        refused("day grant", data("enroll", "bytes,bytes", flip(hashes, 0), order))
        refused(
            "population projection",
            data("enroll", "bytes,bytes", hashes, flip(order, 3)),
        )
        send("enroll", data("enroll", "bytes,bytes", hashes, order))
        values = read(data("totals"), "uint256[12]")
        check(
            values[:5]
            == (
                m["w"],
                m["x"],
                m["f"],
                m["omitted"]["weight"],
                m["omitted"]["slot"],
            ),
            "wrong day totals or omission",
        )
        check(
            values[5:9] == (0, 0, 0, 0) and values[9] == m["minimumVote"],
            "wrong initial tally",
        )
        print(n, "setup", [(b["gas"], b["size"]) for b in records], flush=True)
        checked_count = eligible = cursor = 0
        outcomes = []
        for leaf, (rows_in_slot, slot) in enumerate(
            zip(slots, m["slots"], strict=True)
        ):
            duty = 3208 + leaf
            check(
                read(data("digest", "uint256", duty), "bytes32").hex()
                == slot["nativeDigest"],
                "different native vote digest",
            )
            for j in range(0, len(rows_in_slot), MAX):
                batch = rows_in_slot[j : j + MAX]

                def vote(payload, included, slot_number=duty):
                    return data(
                        "vote", "uint64,uint64,bytes", slot_number, included, payload
                    )

                blob = b"".join(batch)
                raw = vote(blob, duty + 1)
                if not cursor:
                    refused("inclusion", vote(blob, duty))
                    for label, offset, err in [
                        ("index", 3, ""),
                        ("claimed leaf", 7, ""),
                        ("message", 48, ""),
                        ("physical leaf", 91, "WrongLeaf()"),
                        ("weight", 2391, ""),
                        ("status", 2392, ""),
                    ]:
                        refused(label, vote(flip(blob, offset), duty + 1), err)
                    swapped = blob[:88] + batch[1][88:2352] + blob[2352:]
                    refused(
                        "other signature", vote(swapped, duty + 1), "InvalidSignature()"
                    )
                    refused("duplicate signer", vote(batch[1] + blob[2393:], duty + 1))
                body, verifier = read(raw, "(uint256,uint256)")
                check(0 < verifier < body, "wrong execution counters")
                send(
                    "vote",
                    raw,
                    slot=duty,
                    included=duty + 1,
                    leaf=leaf,
                    offset=j,
                    count=len(batch),
                    bodyGas=body,
                    verifierGas=verifier,
                )
                if not cursor:
                    refused("consumed batch", raw)
                cursor += 1
            prev = values
            values = read(data("totals"), "uint256[12]")
            eligible += slot["eligible"]
            checked_count += slot["signed"]
            check(
                values[5:8]
                == (
                    checked_count,
                    eligible,
                    slot["cumulativeActiveWeight"],
                ),
                "wrong slot totals",
            )
            check(
                values[7] - prev[7] == slot["activeWeight"] and values[10] == cursor,
                "wrong slot credit",
            )
            check(
                values[8] == (values[7] if leaf < 7 else m["timelyWeight"]),
                "wrong timely weight",
            )
            outcomes.append(
                {
                    "slot": duty,
                    "leaf": leaf,
                    "included": duty + 1,
                    "signed": values[5] - prev[5],
                    "eligible": values[6] - prev[6],
                    "weight": values[7] - prev[7],
                    "cumulative": values[7],
                }
            )
        check(values[10] == values[11] and values[5] == n - 1, "incomplete vote set")
        check(
            values[7] + values[3] == values[1] and values[7] == m["afterLate"],
            "wrong final tally",
        )
        check(
            (values[8] >= values[9]) == m["timelyJustified"],
            "different timely decision",
        )
        check(
            (values[7] >= values[9]) == m["afterLateJustified"],
            "different late decision",
        )

    def summarize(bills):
        return {k: sum(b[k] for b in bills) for k in ["gas", "size", "floor"]} | {
            "calls": len(bills),
            "maxGas": max(b["gas"] for b in bills),
            "maxBytes": max(b["size"] for b in bills),
        }

    report = {
        k: m[k]
        for k in [
            "keys",
            "oracleSha256",
            "grantsSha256",
            "configPin",
            "roster",
            "grantPin",
            "w",
            "x",
            "f",
            "minimumVote",
            "omitted",
            "timelyWeight",
            "afterLate",
            "timelyJustified",
            "afterLateJustified",
            "votes",
            "signatureBytes",
            "wireBytes",
        ]
    }
    report.update(
        manifest=pin,
        oracleProjectionKeccak=keccak(order).hex(),
        slots=outcomes,
        activeSigners=eligible,
        controls=controls,
        bodyGas=sum(b.get("bodyGas", 0) for b in records),
        verifierGas=sum(b.get("verifierGas", 0) for b in records),
        setup=summarize([b for b in records if b["action"] != "vote"]),
        votesOnly=summarize([b for b in records if b["action"] == "vote"]),
        total=summarize(records),
        receipts=records,
    )
    print(n, "votes", report["votesOnly"], flush=True)
    return report
