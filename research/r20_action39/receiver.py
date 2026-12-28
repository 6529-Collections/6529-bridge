"""Three mutually exclusive receiver exercises on simulator-only branches."""

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.action import DEST
from research.r20.local import advance_time
from research.r20_resume.archive import CONTROLLER
from research.r20_reuse import outbound as src
from research.r20_wallet31.__main__ import error, replace
from research.r20_wallet31.lab import send
from tools.r19.sepolia import calldata
from tools.r19.shs_cost import hx, raw

from . import evidence as ev

APPLICATION = hx(DEST)
CONSUME = {
    5776: "4d948c2b7816c634fc75539b20594dba96fb8e215d63da964f25c72332c56ed5",
    5800: "52d7b7aa16a5df0ceade86c2194a53aaa25bc388cc3be821ac77887b1e8ca43b",
}


def deploy(rpc, init, expected):
    actor = rpc("eth_accounts")[9]
    check(
        rpc("eth_chainId") == hex(31337)
        and rpc("eth_getTransactionCount", actor, "latest") == "0x0"
        and rpc("eth_getCode", APPLICATION, "latest") == "0x",
        "wrong chain or receiver position",
    )
    receipt = send(rpc, None, init, seat=9)
    check(
        receipt["contractAddress"] == APPLICATION
        and rpc("eth_getCode", APPLICATION, "latest") == hx(expected),
        "wrong receiver deployment",
    )
    return {
        "tx": receipt["transactionHash"],
        "number": ev.quantity(receipt["blockNumber"]),
        "from": actor,
        "gas": ev.quantity(receipt["gasUsed"]),
        "bytes": len(raw(init)),
        "calldata": hx(keccak(raw(init))),
    }


def requests(artifact, item, other, evidence):
    def direct(x):
        msg = calldata(artifact, "consume", *x.arguments())
        check(keccak(raw(msg)).hex() == CONSUME[x.slot], "direct request")
        return msg

    def submit(payload):
        args = replace(item.arguments(), 2, payload)
        if evidence is None:
            return calldata(artifact, "consume", *args)
        return calldata(artifact, "advanceAndConsume", evidence, *args)

    good = submit(bytes([1]) * 32)
    return [
        ("different payload", submit(bytes([2]) * 32), "WrongAction"),
        ("atomic" if evidence is not None else "consume", good, None),
        ("same observation", direct(item), "AlreadyRecorded"),
        ("other observation", direct(other), "AlreadyRecorded"),
        ("expired", direct(item), "NotUsable"),
    ]


def stores(rpc):
    return tuple(
        rpc("eth_getProof", addr, [], "latest")["storageHash"]
        for addr in (CONTROLLER, APPLICATION)
    )


def exercise(rpc, contracts, artifact, item, other, expected_storage, evidence=None):
    atomic = evidence is not None
    calls = requests(artifact, item, other, evidence)
    data = {
        "code": {
            k: rpc("eth_getCode", v["address"], "latest") for k, v in contracts.items()
        },
        "transactions": [],
    }
    actors = rpc("eth_accounts")

    def preview(msg, reason=None):
        tx = {"from": actors[1], "to": APPLICATION, "data": msg, "gas": hex(16_000_000)}
        return rpc(
            "eth_call", tx, "latest", expected_error=error(reason) if reason else None
        )

    def inspect(opening, used, reason=None):
        answer = preview(calldata(artifact, "inspect", *opening.arguments()), reason)
        if not reason:
            check(
                answer == hx(encode(["bytes32", "bool"], [src.EVENT, used])),
                "inspection",
            )

    def submit(index, seat):
        label, request, reason = calls[index]
        old = stores(rpc)
        if label != "expired":
            answer = preview(request, reason)
            if not reason:
                check(answer == hx(src.EVENT), "wrong response")
        receipt = send(rpc, APPLICATION, request, seat=seat, ok=not reason)
        if reason:
            check(stores(rpc) == old, "partial effect")
        if label == "expired":
            preview(request, reason)
        data["transactions"].append(ev.entry(rpc, receipt, label, reason))
        return receipt

    # Preflight may use a different relay from the one submitting the exact request.
    inspect(other, False)
    inspect(item, False, "Unavailable" if atomic else None)
    data["initial"] = ev.capture(rpc)
    submit(0, 3)
    data["before"] = ev.capture(rpc)
    inspect(item, False, "Unavailable" if atomic else None)
    chosen = submit(1, 2)
    check(chosen["from"] == actors[2] and actors[2] != actors[1], "relayer")
    data["after"] = ev.capture(rpc)
    check(stores(rpc)[0] == expected_storage, "different controller effect")
    for opening, other_path in ((item, other.proof), (other, item.proof)):
        inspect(opening, True)
        o, p, y, path = opening.arguments()
        previous = replace(o, 0, replace(o[0], 11, 27))
        for args, reason in (
            ((o, p, y, other_path), "WrongBlock"),
            ((o, bytes([2]) * 32, y, path), "WrongKey"),
            ((previous, p, y, path), "Unavailable"),
        ):
            preview(calldata(artifact, "inspect", *args), reason)
    submit(2, 1)
    submit(3, 4)
    advance_time(rpc, ev.LAST)
    for opening in (item, other):
        inspect(opening, True)
    data["last"] = ev.capture(rpc)
    rpc("evm_setNextBlockTimestamp", ev.EXPIRED)
    submit(4, 4)
    for opening in (item, other):
        inspect(opening, True, "NotUsable")
    data["expired"] = ev.capture(rpc)
    data["blocks"] = ev.headers(rpc, data["initial"], data["expired"])
    tip = data["expired"]["header"]
    rows = ev.verify(data, contracts, item, atomic, calls, tip)
    return data, {
        "slot": item.slot,
        "atomic": atomic,
        "tip": tip,
        "transactions": rows,
        "success": rows[1],
        "recordedAt": ev.quantity(data["after"]["header"]["timestamp"]),
        "previewFrom": actors[1],
    }


def late(rpc, contracts, request):
    """Run before the successful atomic branch in its own snapshot."""
    snap = rpc("evm_snapshot")
    advance_time(rpc, ev.LAST)
    tx = {
        "from": rpc("eth_accounts")[2],
        "to": APPLICATION,
        "data": request,
        "gas": hex(16_000_000),
    }
    check(rpc("eth_call", tx, "latest") == hx(src.EVENT), "last second preview")
    data = {
        "last": ev.capture(rpc),
        "code": {
            role: rpc("eth_getCode", spec["address"], "latest")
            for role, spec in contracts.items()
        },
    }
    rpc("evm_setNextBlockTimestamp", ev.EXPIRED)
    receipt = send(rpc, APPLICATION, request, seat=2, ok=False)
    rpc("eth_call", tx, "latest", expected_error=error("NotUsable"))
    data["expired"] = ev.capture(rpc)
    data["attempt"] = ev.entry(rpc, receipt, "expired atomic", "NotUsable")
    data["blocks"] = ev.headers(rpc, data["last"], data["expired"])
    summary = ev.verify_late(data, contracts, request, data["expired"]["header"])
    check(rpc("evm_revert", snap), "restore unspent branch")
    return data, summary
