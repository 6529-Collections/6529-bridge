"""Check the same call against two fixed destinations and a common simulator state."""

from eth_hash.auto import keccak

from reader.codec import check
from research.r20_action39 import evidence as ev
from research.r20_action39.proofs import PUBLISHED, ROOTS
from research.r20_action39.receiver import APPLICATION
from research.r20_reuse import outbound as src
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import hx, raw

from .build import RUNTIME

FORWARDER = "0x95bd8d42f30351685e96c62eddc0d0613bf9a87a"
EARLY = 1794201460
# preview second, inclusion second, receiver error, forwarder error,
# expected state before and after (0: first root, 1: both, 2: both and event).
CASES = {
    "already published": (EARLY - 1, EARLY, "BadSequence", "Published", 1, 1),
    "wrong payload": (EARLY - 1, EARLY, "WrongAction", "WrongIntent", 0, 0),
    "wrong proposal": (EARLY - 1, EARLY, "WrongKey", "WrongIntent", 0, 0),
    "other proof": (EARLY - 1, EARLY, "WrongBlock", "WrongBlock", 0, 0),
    "expiry": (ev.LAST, ev.EXPIRED, "NotUsable", "OutsideWindow", 0, 0),
    "last second": (ev.LAST - 1, ev.LAST, None, None, 0, 2),
    "valid": (EARLY - 1, EARLY, None, None, 0, 2),
    "repeat": (EARLY, EARLY + 1, "BadSequence", "Delivered", 2, 2),
}
FALLBACK = (EARLY - 1, EARLY, None, None, 1, 2)


def calls(artifact, forwarder, items, packet):
    first, second = items
    o, p, y, path = second.arguments()
    changes = {
        "wrong payload": (o, p, bytes([2]) * 32, path),
        "wrong proposal": (o, bytes([2]) * 32, y, path),
        "other proof": (o, p, y, first.proof),
    }
    messages = {}
    for label in CASES:
        args = changes.get(label, second.arguments())
        request = calldata(artifact, "advanceAndConsume", packet, *args)
        check(
            request == calldata(forwarder, "advanceAndConsume", packet, *args),
            "different ABI",
        )
        messages[label] = request
    check(
        keccak(raw(messages["valid"])).hex()
        == "9f24480659afe22094e75dd7a3e273f74a456a7c315f95b8bbc2d8ee54b915ee",
        "different atomic request",
    )
    messages["consume"] = calldata(artifact, "consume", *second.arguments())
    return messages


def snapshot(rpc):
    p = ev.capture(rpc)
    p["forwarder"] = rpc("eth_getProof", FORWARDER, [], p["header"]["number"])
    return p


def state(p, contracts, code, stage):
    archive = [
        (ROOTS[s], PUBLISHED[s] if stage > 0 or s == 5776 else None) for s in src.SLOTS
    ]
    records = [(hx(src.EVENT), hx(bytes([1]) * 32) if stage == 2 else None)]
    for name, values in (
        ("receiver", records),
        ("archive", archive),
        ("forwarder", []),
    ):
        ev.account(p["header"], contracts[name], p[name], code[name], values)


def verify(label, guarded, msg, data, contracts, code, item, storage):
    check(
        contracts["forwarder"] == {"address": FORWARDER, "codeHash": RUNTIME},
        "unexpected forwarder",
    )
    preview, at, direct, early, before, after = CASES.get(label, FALLBACK)
    refused = early if guarded else direct
    b, c = data["blocks"]
    ev.wire(b)
    ev.wire(c)
    check(
        ev.header(b) == data["before"]["header"]
        and ev.header(c) == data["after"]["header"]
        and ev.quantity(b["timestamp"]) == preview
        and ev.quantity(c["timestamp"]) == at
        and c["parentHash"] == b["hash"]
        and ev.quantity(c["number"]) == ev.quantity(b["number"]) + 1,
        "wrong local interval",
    )
    state(data["before"], contracts, code, before)
    state(data["after"], contracts, code, after)
    n, action, reason, digest, gas, sender, to = ev.transaction(data["tx"], c)
    request = raw(msg)
    check(
        action == label
        and reason == refused
        and digest == hx(keccak(request))
        and to == (FORWARDER if guarded else APPLICATION),
        "wrong method or destination",
    )
    if refused:
        check(
            all(
                data["before"][role]["storageHash"]
                == data["after"][role]["storageHash"]
                for role in contracts
            ),
            "partial effect",
        )
    else:
        ev.effect(data["tx"]["receipt"]["logs"], item, label != "consume")
        check(
            data["after"]["archive"]["storageHash"] == storage,
            "different published state",
        )
    zeros = request.count(0)
    floor = 21000 + 10 * (zeros + 4 * (len(request) - zeros))
    check(gas >= floor, "below Prague data floor")
    return {
        "label": label,
        "guarded": guarded,
        "gas": gas,
        "from": sender,
        "to": to,
        "number": n,
        "time": at,
        "bytes": len(request),
        "calldata": digest,
        "tx": data["tx"]["receipt"]["transactionHash"],
        "expectedError": refused,
        "floor": floor,
        "before": b["hash"],
        "after": c["hash"],
    }


def compare(artifact, forwarder, items, packet, report, captures):
    messages = calls(artifact, forwarder, items, packet)

    def check_row(label, side):
        return verify(
            label,
            side == "guarded",
            messages[label],
            captures[label][side],
            report["contracts"],
            report["code"],
            items[1],
            report["publishedStorage"],
        )

    outcomes = {}
    for label in CASES:
        direct = check_row(label, "direct")
        guarded = check_row(label, "guarded")
        check(
            all(
                direct[k] == guarded[k]
                for k in ("before", "calldata", "bytes", "from", "floor")
            ),
            "different starting point or inputs",
        )
        afters = [captures[label][s]["after"] for s in ("direct", "guarded")]
        check(
            all(
                afters[0][role]["storageHash"] == afters[1][role]["storageHash"]
                for role in report["contracts"]
            ),
            "different storage outcome",
        )
        outcomes[label] = {
            "direct": direct,
            "guarded": guarded,
            "saved": direct["gas"] - guarded["gas"],
        }
    fallback = check_row("consume", "direct")
    check(
        fallback["before"] == outcomes["already published"]["direct"]["before"],
        "wrong fallback context",
    )
    check(
        outcomes["valid"]["guarded"]["after"] == outcomes["repeat"]["direct"]["before"],
        "repeat must follow delivery",
    )
    check(
        all(
            outcomes[label]["direct"]["before"] == outcomes["valid"]["direct"]["before"]
            for label in ("wrong payload", "wrong proposal", "other proof")
        ),
        "different starting state",
    )
    delivery = outcomes["valid"]
    expiry = outcomes["expiry"]
    check(
        all(
            outcomes[k]["guarded"]["gas"] == outcomes[k]["guarded"]["floor"]
            for k in (
                "expiry",
                "wrong payload",
                "wrong proposal",
                "already published",
                "repeat",
            )
        )
        and all(
            outcomes["last second"][k]["gas"] == delivery[k]["gas"]
            for k in ("direct", "guarded")
        ),
        "unexpected metering",
    )
    deploy = report["deployment"]["gas"]
    return {
        "paired": outcomes,
        "fallback": fallback,
        "extraGasForOneDeliveryIncludingDeployment": deploy - delivery["saved"],
        "savedGasForOneExpiredRequestIncludingDeployment": expiry["saved"] - deploy,
        "savedGasForWrongPayloadThenDeliveryIncludingDeployment": outcomes[
            "wrong payload"
        ]["saved"]
        + delivery["saved"]
        - deploy,
    }
