"""Offline verifier for the action-c destination captures. Requires separate trusted pins."""

import json
from hashlib import sha256
from pathlib import Path

import rlp
from eth_abi import decode, encode
from eth_hash.auto import keccak
from trie import HexaryTrie

from finality.codec import hx
from reader.codec import blob, check, parse
from research.r20.action import DEST
from research.r20.model import OBS, START, STEP
from research.r20_reuse import outbound as src

from .common import header, quantity, wire
from .storage import EMPTY, check_states

RECORDED = hx(keccak(b"Recorded(bytes32,bytes32,bytes32,bytes32)"))
REMEMBERED = hx(keccak(f"Remembered(bytes32,bytes32,{OBS})".encode()))
# Independent action-c reference projections. They bind test-only diagnostic
# labels and costs, which cannot all be inferred from Ethereum receipts.
EXPECTED = {
    "direct": "34ca9562fb064f3c79452afac6a23d4ab43352f1e0cea4a70967d75c74227a79",
    "bundle": "55e6ce231246ed2c8a1855c1d9a43cc69d1e58a35fa65aa7ee75783162014600",
    "single": "3ea84639d0b58f7bf28b919e1f8cfa836ce9a16019d46fb213e8dfca7c022a53",
    "ready": "689ae5551a44612cc0190059e666a6e77d7a9c72971a1a1b9b9b83476e0b269a",
    "published": "82fa520347585ac5c47f1a71b84d852f83392d841c61f98d60e6bb7404878676",
    "full": "cb73e57685da615ab87c3626297aa66308df550d8ac14fcfd1f8abe3972a5c21",
}


def claims(data, pin):
    mode = pin["mode"]
    check(
        data["mode"] == mode
        and mode in EXPECTED
        and pin["chainId"] == data["chainId"] == 31337
        and pin["receiver"]["address"] == hx(DEST)
        and pin["event"] == hx(src.EVENT)
        and blob(pin["payload"]) == bytes([1]) * 32,
        "wrong trial",
    )
    for row, slot in zip(data["observations"], src.SLOTS, strict=True):
        encoded = blob(row["abi"], 480)
        (obs,) = decode([OBS], encoded)
        e, at, through, roster = obs
        check(
            encode([OBS], [obs]) == encoded
            and keccak(encoded) == blob(row["stored"])
            and e[0] == src.NETWORK_ID
            and e[1] == blob(row["source"])
            and e[3] * 8 == e[4] == e[5] == row["slot"] == slot
            and e[6] == START + slot * STEP
            and e[7:10] == (20, src.SCHEDULE, roster)
            and e[11] == (20 if mode == "full" else 24)
            and at == slot + 16
            and through == at + (0 if mode == "full" else 7)
            and row["deliveredHere"] is (slot == src.SLOTS[int(mode == "full")]),
            "different V20/V24 observation",
        )


def root(payload):
    trie = HexaryTrie({})
    trie[rlp.encode(0)] = payload
    return trie.root_hash


def transaction(entry, block):
    receipt = entry["receipt"]
    raw = blob(entry["raw"], None, limit=131072)
    tid = hx(keccak(raw))
    check(
        raw[0] == 2
        and receipt["type"] == "0x2"
        and receipt["transactionHash"] == tid
        and block["transactions"] == [tid]
        and receipt["transactionIndex"] == "0x0"
        and receipt["blockHash"] == block["hash"]
        and receipt["blockNumber"] == block["number"]
        and receipt["blockTimestamp"] == quantity(block["timestamp"])
        and receipt["contractAddress"] is None
        and root(raw) == blob(block["transactionsRoot"]),
        "transaction inclusion",
    )
    fields = rlp.decode(raw[1:])
    check(
        len(fields) == 12
        and fields[0] == rlp.sedes.big_endian_int.serialize(31337)
        and fields[5] == blob(receipt["to"], 20)
        and fields[6] == b"",
        "transaction fields",
    )
    status = quantity(receipt["status"])
    check(
        status == int(entry["refused"] is None)
        and bool(receipt["logs"]) == bool(status)
        and receipt["gasUsed"] == receipt["cumulativeGasUsed"] == block["gasUsed"]
        and receipt["logsBloom"] == block["logsBloom"],
        "execution status",
    )
    logs = []
    for i, event in enumerate(receipt["logs"]):
        check(
            event["removed"] is False
            and quantity(event["logIndex"]) == i
            and event["blockTimestamp"] == block["timestamp"]
            and all(
                event[k] == receipt[k]
                for k in (
                    "blockHash",
                    "blockNumber",
                    "transactionIndex",
                    "transactionHash",
                )
            ),
            "log position",
        )
        logs.append(
            [
                blob(event["address"], 20),
                [blob(t) for t in event["topics"]],
                blob(event["data"], None),
            ]
        )
    gas = quantity(receipt["gasUsed"])
    encoded = b"\x02" + rlp.encode([status, gas, blob(receipt["logsBloom"], 256), logs])
    check(root(encoded) == blob(block["receiptsRoot"]), "receipt inclusion")
    return [
        quantity(block["number"]),
        entry["action"],
        entry["refused"],
        hx(keccak(fields[7])),
        gas,
        receipt["from"],
        receipt["to"],
    ]


def history(data, pin):
    blocks = data["blocks"]
    check(
        4 <= len(blocks) <= 24 and blocks[-1]["hash"] == pin["expired"]["hash"],
        "wrong endpoint",
    )
    rows = []
    logs = []
    previous = None
    for block in blocks:
        check(wire(block) == block["headerRlp"], "block bytes")
        if previous:
            check(
                block["parentHash"] == previous["hash"]
                and quantity(block["number"]) == quantity(previous["number"]) + 1
                and quantity(block["timestamp"]) >= quantity(previous["timestamp"]),
                "branch continuity",
            )
        previous = block
        if block["transactions"]:
            tx = data["transactions"][len(rows)]
            rows.append(transaction(tx, block))
            logs.extend(tx["receipt"]["logs"])
        else:
            check(
                block["transactionsRoot"] == block["receiptsRoot"] == hx(EMPTY)
                and block["gasUsed"] == "0x0"
                and block["logsBloom"] == hx(bytes(256)),
                "nonempty block",
            )
    check(len(rows) == len(data["transactions"]), "extra transaction")
    headers = [header(b) for b in blocks]
    before, after, last, expired = [
        headers.index(pin[k]) for k in ("before", "after", "header", "expired")
    ]
    check(
        before + 1 == after < last == expired - 2
        and expired == len(blocks) - 1
        and src.VALID_FROM <= quantity(pin["after"]["timestamp"]) * 1000 < src.UNTIL
        and quantity(pin["header"]["timestamp"]) == (src.UNTIL - 1) // 1000
        and quantity(pin["expired"]["timestamp"]) * 1000 >= src.UNTIL,
        "different effect timeline",
    )

    (event,) = [e for e in logs if e["topics"][0] == RECORDED]
    (origin,) = [row for row in data["observations"] if row["deliveredHere"]]
    check(
        event["blockHash"] == pin["after"]["hash"]
        and event["address"] == pin["receiver"]["address"]
        and event["topics"][1:] == [pin["event"], hx(src.PROPOSAL), origin["source"]]
        and event["data"] == pin["payload"],
        "different recorded effect",
    )
    notes = [e for e in logs if e["topics"][0] == REMEMBERED]
    for note, row in zip(
        notes, [] if pin["mode"] == "full" else data["observations"], strict=True
    ):
        check(
            note["address"] == pin["archive"]["address"]
            and note["topics"][1:] == [row["source"], row["stored"]]
            and note["data"] == row["abi"],
            "different remembered state",
        )
    check(
        rows[-1][0] == quantity(pin["expired"]["number"])
        and rows[-1][2] == "NotUsable()",
        "missing expiry refusal",
    )
    return rows, event["transactionHash"]


def digest(reference, observations, archive, receiver, rows):
    values = [
        reference,
        observations,
        archive["address"],
        archive["codeHash"],
        receiver["address"],
        receiver["codeHash"],
        rows,
    ]
    return sha256(
        json.dumps(values, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def verify(evidence, pin):
    """The caller must supply an independently obtained anchor for this replay."""
    claims(evidence, pin)
    check_states(evidence, pin)
    rows, tid = history(evidence, pin)
    check(
        digest(
            pin["reference"],
            evidence["observations"],
            pin["archive"],
            pin["receiver"],
            rows,
        )
        == EXPECTED[pin["mode"]],
        "different rehearsal",
    )
    return {
        "mode": pin["mode"],
        "header": pin["header"],
        "effect": tid,
        "blocks": len(evidence["blocks"]),
        "transactions": len(rows),
        "refused": sum(bool(r[2]) for r in rows),
    }


if __name__ == "__main__":
    import sys

    proof, anchor = (parse(Path(p).read_bytes()) for p in sys.argv[1:])
    print(json.dumps(verify(proof, anchor), sort_keys=True))
