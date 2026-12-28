"""Open charged source transactions under a later, separately authorized block.

The action experiment has one transaction per block. There are no other
transaction or result leaves. All other sections of the body contribute
to the section proof. This code does not verify transaction signatures.
"""

from eth_abi import decode
from eth_hash.auto import keccak

from finality.codec import h, root
from reader.codec import check, num, u
from research.r20_compact.source import history
from research.r20_native.replay import describe
from research.r20_reuse.archive18 import Readers
from tools.r19.daily_cost import hx
from tools.r19.sepolia import calldata, raw

HISTORICAL = "ArchivedTransaction"
READER = "NativeTransactionReader"
RETURN = [
    "uint64",
    "bytes32",
    "bytes32",
    "bool",
    "uint16",
    "uint32",
    "uint128",
    "uint64",
]


def section_path(items, ordinal):
    """Use the native list rule that an odd node advances without a sibling."""
    check(0 <= ordinal < len(items) <= 6, "body position")
    siblings = []
    while len(items) > 1:
        if ordinal ^ 1 < len(items):
            siblings.append(items[ordinal ^ 1])
        ordinal //= 2
        items = [
            h("MerkleNode.v1", items[i], items[i + 1])
            if i + 1 < len(items)
            else items[i]
            for i in range(0, len(items), 2)
        ]
    return u(len(siblings), 1) + b"".join(siblings)


def proof(frame, tx):
    block = frame[0]
    at = 422 + 25 * num(block[322:326])
    header = block[4:at]
    body = block[at:]
    size = num(body[4:8])
    check(body[:4] == bytes.fromhex("41020001") and 1 <= size <= 6, "unsupported body")
    (admitted,) = frame[-1]
    txid, sigs = admitted
    check(
        txid == raw(tx["txId"])
        and sigs == raw(tx["sigCE"])
        and tx["index"] == 0
        and tx["txSiblings"] == []
        and tx["resultSiblings"] == [],
        "not a single source transaction",
    )
    position = -1
    offset = 8
    last = 0
    sections = []
    for i in range(size):
        tag = num(body[offset : offset + 2])
        count = num(body[offset + 2 : offset + 6])
        offset += 6
        check(
            last < tag <= 6 and 0 < count <= (len(body) - offset) // 4,
            "wrong source section",
        )
        last = tag
        leaves = []
        for _ in range(count):
            width = num(body[offset : offset + 4])
            offset += 4
            check(0 < width <= len(body) - offset, "short item")
            item = body[offset : offset + width]
            offset += width
            if tag == 6:
                check(
                    count == 1 and item == raw(tx["signedCE"]) and item.endswith(sigs),
                    "signed item mismatch",
                )
                position = i
                leaves.append(h("TxLeaf.v1", txid, keccak(sigs)))
            else:
                leaves.append(h("BodyItem.v1", tag, keccak(item)))
        section = root("BodySection.v1", leaves)
        sections.append(h("BodySectionLeaf.v1", tag, section))
    check(
        offset == len(body) and root("BodyRoot.v1", sections) == header[248:280],
        "unmatched source body",
    )
    proof = (
        u(1, 4)
        + keccak(sigs)
        + b"\x00"
        + u(position, 1)
        + u(size, 1)
        + section_path(sections, position)
    )
    row = raw(tx["resultCE"])
    check(len(row) == 62 and row[:32] == txid, "source result framing")
    return (
        header,
        bytes.fromhex("0102") + proof,
        bytes.fromhex("0103") + proof + row[32:] + b"\x00",
    )


def install(lab, source, pin, artifacts):
    previous = lab.out
    lab.out = Readers(artifacts)
    lab.push(READER, "constructor", lab.addresses[source], pin)
    lab.out = previous


def read_results(lab, frames, finalized_height, *, observation=None):
    target = READER if observation is None else HISTORICAL
    fields = frames[finalized_height - 1][1]
    rows = []
    for tx in frames.transactions:
        height = tx["height"]
        frame = frames[height - 1]
        block = describe(frame)[1]
        header, inc, pair = proof(frame, tx)
        path = history(frames, height, finalized_height)
        txid = raw(tx["txId"])
        signed_hash = raw(tx["signaturesHash"])
        code, detail, fee, work = (
            tx["code"],
            tx["detail"],
            int(tx["feePaid"]),
            tx["ruUsed"],
        )
        args = [fields, path, header, 0, txid]
        if observation is not None:
            check(observation[0][5] == finalized_height, "wrong requested height")
            args.insert(0, observation)
        calls = []
        for opening, tail in (
            (inc, (False, 0, 0, 0, 0)),
            (pair, (True, code, detail, fee, work)),
        ):
            reply = lab.call(target, "transaction", *args, opening)
            check(
                decode(RETURN, reply) == (height, block, signed_hash, *tail),
                "wrong result or inclusion",
            )
            data = raw(calldata(lab.artifacts[target], "transaction", *args, opening))
            calls.append(
                {
                    "schema": hx(opening[:2]),
                    "inputBytes": len(data),
                    "dataHash": hx(keccak(data)),
                    "result": hx(reply),
                }
            )
        rows.append(
            {
                "id": hx(txid),
                "height": height,
                "code": code,
                "detail": detail,
                "sourceFee": str(fee),
                "work": work,
                "calls": calls,
            }
        )
    check(
        len(rows) == 4
        and [r["code"] for r in rows] == [0, 0, 0, 0x2208]
        and all(int(r["sourceFee"]) > 0 for r in rows),
        "unexpected execution disposition",
    )
    return rows


def cross_check(lab, frames, first, second, *groups):
    """Read the same successful and refused transactions at both roots."""

    def outputs(g):
        return [[c["result"] for c in row["calls"]] for row in g]

    check(all(outputs(g) == outputs(groups[0]) for g in groups[1:]), "changing outcome")
    tx = frames.transactions[-1]
    height = tx["height"]
    final = first[0][5]
    header, inc, pair = proof(frames[height - 1], tx)
    path = history(frames, height, final)
    args = (frames[final - 1][1], path, header, 0, raw(tx["txId"]))
    wrong = ((*first[0][:11], first[0][11] + 1), *first[1:])
    lab.push(
        HISTORICAL, "transaction", wrong, *args, pair, seat=1, refused="Unavailable()"
    )
    lab.push(
        HISTORICAL, "transaction", second, *args, inc, seat=1, refused="WrongState()"
    )
    check(
        pair[len(inc) : len(inc) + 2] == u(8712, 2), "unexpected repeated action status"
    )
    changed = pair[: len(inc)] + bytes(2) + pair[len(inc) + 2 :]
    lab.push(
        HISTORICAL,
        "transaction",
        first,
        *args,
        changed,
        seat=2,
        refused="WrongResult()",
    )
