"""Small local EVM witnesses. A host must pin each branch's final block separately."""

from eth_hash.auto import keccak

from reader.codec import check, u
from research.r20.action import DEST
from research.r20_compact.replay import REMEMBERED, SUPPORT
from research.r20_destination.common import header, key, quantity, wire
from research.r20_destination.storage import account
from research.r20_destination.verify import RECORDED, transaction
from research.r20_large_meter.evidence import read
from research.r20_resume.archive import CONTROLLER
from research.r20_reuse import outbound as src
from tools.r19.shs_cost import hx, raw

from .proofs import PUBLISHED, ROOTS

LAST = (src.UNTIL - 1) // 1000
EXPIRED = LAST + 1


def publication(logs, item):
    """Require a real application publication, distinct from a handover or vote target."""
    slot = item.slot
    (seen,) = [log for log in logs if log["topics"][0] == REMEMBERED]
    (vote,) = [log for log in logs if log["topics"][0] == SUPPORT]
    check(
        seen["address"] == vote["address"] == CONTROLLER
        and seen["topics"][1:] == [ROOTS[slot], PUBLISHED[slot]]
        and raw(seen["data"]) == item.abi
        and vote["topics"][1:]
        == [
            hx(u((slot + 16) // 8, 32)),
            hx(item.observation[0][10]),
            hx(item.terminal),
        ],
        "wrong publication or support",
    )
    stop, weight, w, x, f = read(["uint64"] * 5, raw(vote["data"]))
    check(
        stop == slot + 23
        and 0 < weight <= x <= w
        and f <= w
        and 6 * weight > 2 * max(2 * x, w - f),
        "support",
    )
    return {"slot": slot, "through": stop, "weight": weight, "W": w, "X": x, "F": f}


def effect(logs, item, atomic):
    if atomic:
        publication(logs, item)
    else:
        check(len(logs) == 1, "unexpected extra events")
    (event,) = [log for log in logs if log["address"] == hx(DEST)]
    check(
        event["topics"] == [RECORDED, hx(src.EVENT), hx(src.PROPOSAL), ROOTS[item.slot]]
        and event["data"] == hx(bytes([1]) * 32),
        "different recorded action",
    )


def capture(rpc):
    """Get mapping proofs immediately. Old account tries need not be kept by the simulator."""
    block = rpc("eth_getBlockByNumber", "latest", False)
    wire(block)

    def proof(address, ids):
        return rpc("eth_getProof", address, [key(i) for i in ids], block["number"])

    return {
        "header": header(block),
        "archive": proof(CONTROLLER, ROOTS.values()),
        "receiver": proof(hx(DEST), [hx(src.EVENT)]),
    }


def entry(rpc, receipt, action, refused):
    return {
        "raw": rpc("eth_getRawTransactionByHash", receipt["transactionHash"]),
        "receipt": receipt,
        "action": action,
        "refused": refused,
    }


def headers(rpc, first, last):
    start, stop = (quantity(x["header"]["number"]) for x in (first, last))
    check(0 < stop - start < 24, "branch size")
    return [rpc("eth_getBlockByNumber", hex(n), False) for n in range(start, stop + 1)]


def verify(data, contracts, item, atomic, calls, tip):
    """Check one continuous branch through the expired call, using externally supplied context."""
    blocks = data["blocks"]
    check(4 <= len(blocks) <= 24 and header(blocks[-1]) == tip, "unexpected branch")
    by_height = {}
    tx_blocks = []
    for i, b in enumerate(blocks):
        wire(b)
        if i:
            last = blocks[i - 1]
            check(
                b["parentHash"] == last["hash"]
                and quantity(b["number"]) == quantity(last["number"]) + 1
                and quantity(b["timestamp"]) >= quantity(last["timestamp"]),
                "block lineage",
            )
        by_height[b["number"]] = b
        if i and b["transactions"]:
            tx_blocks.append(b)
    rows = []
    accepted = None
    for tx, block, (label, request, refused) in zip(
        data["transactions"], tx_blocks, calls, strict=True
    ):
        order, action, reason, digest, gas, sender, dst = transaction(tx, block)
        check(
            action == label
            and reason == refused
            and digest == hx(keccak(raw(request)))
            and dst == hx(DEST),
            "different receiver transaction",
        )
        if not refused:
            check(accepted is None, "duplicate effect")
            accepted = order
            effect(tx["receipt"]["logs"], item, atomic)
        rows.append(
            {
                "number": order,
                "action": action,
                "expectedError": reason,
                "gas": gas,
                "from": sender,
                "dataBytes": len(raw(request)),
                "calldata": digest,
                "tx": tx["receipt"]["transactionHash"],
            }
        )
    check(accepted is not None, "no effect")
    for label in ("initial", "before", "after", "last", "expired"):
        p = data[label]
        h = p["header"]
        check(h == header(by_height[h["number"]]), "off-branch snapshot")
        before = label in ("initial", "before")
        expected = [
            (ROOTS[s], None if atomic and before and s == 5800 else PUBLISHED[s])
            for s in src.SLOTS
        ]
        values = [(hx(src.EVENT), None if before else hx(bytes([1]) * 32))]
        for role, wanted in (("archive", expected), ("receiver", values)):
            account(h, contracts[role], p[role], data["code"][role], wanted)
    check(
        data["initial"]["header"] == header(blocks[0])
        and quantity(blocks[0]["number"]) == accepted - 2
        and quantity(data["before"]["header"]["number"]) == accepted - 1
        and quantity(data["after"]["header"]["number"]) == accepted
        and item.observation[0][6]
        <= quantity(data["after"]["header"]["timestamp"]) * 1000
        < src.UNTIL
        and quantity(data["last"]["header"]["timestamp"]) == LAST
        and data["expired"]["header"] == tip
        and quantity(tip["timestamp"]) == EXPIRED
        and rows[-1]["expectedError"] == "NotUsable"
        and rows[-1]["number"] == quantity(tip["number"]),
        "delivery or expiry clock",
    )
    for role in ("receiver", "archive"):
        for earlier, later in (
            ("initial", "before"),
            ("after", "last"),
            ("last", "expired"),
        ):
            check(
                data[earlier][role]["storageHash"] == data[later][role]["storageHash"],
                "changed state on refusal",
            )
    return rows


def verify_late(data, contracts, request, tip):
    """The same atomic request first arrives one second after its successful call preview."""
    early, late = data["blocks"]
    wire(early)
    wire(late)
    check(
        header(early) == data["last"]["header"]
        and header(late) == data["expired"]["header"] == tip
        and late["parentHash"] == early["hash"]
        and quantity(late["number"]) == quantity(early["number"]) + 1
        and quantity(early["timestamp"]) == LAST
        and quantity(late["timestamp"]) == EXPIRED,
        "wrong first-use clock",
    )
    n, action, reason, digest, gas, sender, dst = transaction(data["attempt"], late)
    check(
        action == "expired atomic"
        and reason == "NotUsable"
        and digest == hx(keccak(raw(request)))
        and dst == hx(DEST),
        "different expired request",
    )
    for role, expected in (
        ("receiver", [(hx(src.EVENT), None)]),
        ("archive", [(ROOTS[5776], PUBLISHED[5776]), (ROOTS[5800], None)]),
    ):
        for s in ("last", "expired"):
            p = data[s]
            account(p["header"], contracts[role], p[role], data["code"][role], expected)
        check(
            data["last"][role]["storageHash"] == data["expired"][role]["storageHash"],
            "late effect",
        )
    return {
        "number": n,
        "expectedError": reason,
        "calldata": digest,
        "gas": gas,
        "from": sender,
        "dataBytes": len(raw(request)),
        "tip": tip,
    }
