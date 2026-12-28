"""Only use with a fresh, unforked tools.r19.daily_cost.chain()."""

from time import sleep

import rlp
from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19.annual_cost_local import artifact
from tools.r19.compact_cost import tx_record
from tools.r19.daily_cost import hx
from tools.r19.sepolia import calldata, raw

from .action import DEST, KIND, LOCAL, NETWORK, POLICY, TYPE
from .model import ZERO, commitment

BOOK = "FixedHistory"
PLAN = "Handover"
APP = "RecordReceiver"
READER = "HistoricalReader"
EVENT = hx(keccak(b"Recorded(bytes32,bytes32,bytes32,bytes32)"))
OPENED = hx(keccak(b"Opened(uint32,bytes32,bytes32,uint64,bytes32,bytes32)"))


def origin(lab, source, pin, network, schedule, *, verifier_version=20):
    address = lab.addresses[source]
    runtime = raw(lab.rpc("eth_getCode", address, "latest"))
    check(runtime and pin == lab.call(source, "bootstrap"), "wrong local source")
    return (address, keccak(runtime), pin, network, schedule, verifier_version)


def deploy_receiver(lab, trusted, artifacts):
    """Use the pre-agreed CREATE address of the tenth disposable test account."""
    deploy_policy(lab, artifacts, APP, trusted)


def deploy_policy(lab, artifacts, name, *inputs):
    check(name in (APP, "ActionComponent"), "wrong local policy")
    rpc = lab.rpc
    check(rpc("eth_chainId") == hex(LOCAL) and name not in lab.addresses, "local only")
    sender = rpc("eth_accounts")[9]
    check(
        keccak(rlp.encode([raw(sender), 0]))[-20:] == DEST
        and rpc("eth_getTransactionCount", sender, "latest") == "0x0"
        and rpc("eth_getCode", hx(DEST), "latest") == "0x",
        "not the reserved local address",
    )
    app = artifact(artifacts, name, name)
    data = calldata(app, "constructor", *inputs)
    tx = {"from": sender, "data": data, "gas": hex(16_000_000)}
    runtime = raw(rpc("eth_call", tx, "latest"))
    check(0 < len(runtime) <= 24576 and len(raw(data)) <= 49152, "contract size")
    tid = rpc("eth_sendTransaction", tx)
    for _ in range(100):
        receipt = rpc("eth_getTransactionReceipt", tid)
        if receipt:
            break
        sleep(0.02)
    check(
        receipt
        and receipt["status"] == "0x1"
        and receipt["transactionHash"] == tid
        and receipt["contractAddress"] == hx(DEST)
        and receipt["from"] == sender
        and receipt["to"] is None
        and not receipt["logs"]
        and rpc("eth_getCode", hx(DEST), "latest") == hx(runtime),
        "local CREATE",
    )
    block = rpc("eth_getBlockByNumber", receipt["blockNumber"], False)
    check(
        block["transactions"] == [tid] and block["hash"] == receipt["blockHash"],
        "local block",
    )
    lab.artifacts[name], lab.addresses[name] = app, hx(DEST)
    row = tx_record(receipt, name + ".constructor", data)
    row.update(accepted=True, seat=9, preview=None, refused=None)
    lab.receipts.append(row)
    for method, expected in (
        ("BODY", TYPE),
        ("ACTION_TYPE", KIND),
        ("NETWORK", NETWORK),
        ("POLICY", POLICY),
    ):
        check(lab.call(name, method) == expected, "different " + method)


def advance_time(rpc, second):
    """Move forward on this single synthetic chain, then check the mined time."""
    check(rpc("eth_chainId") == hex(LOCAL), "not local")
    old = int(rpc("eth_getBlockByNumber", "latest", False)["timestamp"], 16)
    check(second > old, "time did not advance")
    rpc("evm_setNextBlockTimestamp", second)
    rpc("evm_mine")
    check(
        int(rpc("eth_getBlockByNumber", "latest", False)["timestamp"], 16) == second,
        "clock",
    )


def remember(lab, snap, seat=1):
    digest = commitment(snap.observed)
    check(lab.call(BOOK, "observation", snap.root) == ZERO, "already present")
    _, (event,) = lab.push(BOOK, "next", snap.observed, seat=seat, preview=3 - seat)
    check(
        lab.call(BOOK, "observation", snap.root) == digest
        and event["address"] == lab.addresses[BOOK]
        and event["topics"][1:] == [hx(snap.root), hx(digest)]
        and keccak(raw(event["data"])) == digest,
        "wrong observation",
    )


def open_plan(
    lab, obs, day, plan, roster, expected, seat=1, *, contract=PLAN, getter="table"
):
    ans, (event,) = lab.push(
        contract, "open", obs, day, plan, roster, seat=seat, preview=3 - seat
    )
    keys, weights, count, w, x, first = expected
    check(
        not ans
        and event["address"] == lab.addresses[contract]
        and event["topics"]
        == [OPENED, hx(day.to_bytes(32, "big")), hx(obs[0][1]), hx(plan[322:354])]
        and raw(event["data"])
        == encode(
            ["uint64", "bytes32", "bytes32"],
            [int.from_bytes(plan[354:362], "big"), keys, weights],
        )
        and lab.call(contract, getter, day)
        == encode(
            ["bytes32", "bytes32", "uint32", "uint64", "uint64", "uint64"],
            [keys, weights, count, w, x, first],
        ),
        "different transition",
    )


def consume(lab, observed, action, proof, *, seat):
    args = (observed, action.proposal, action.payload, proof)
    event_id = action.event_id
    check(lab.call(APP, "eventId", action.proposal) == event_id, "different event")
    check(lab.call(APP, "records", event_id) == ZERO, "already used")
    check(
        decode(["bytes32", "bool"], lab.call(APP, "inspect", *args))
        == (event_id, False),
        "not usable",
    )
    result, (event,) = lab.push(APP, "consume", *args, seat=seat, preview=3 - seat)
    check(
        result == event_id
        and event["address"] == hx(DEST)
        and not event["removed"]
        and event["topics"]
        == [EVENT, hx(event_id), hx(action.proposal), hx(observed[0][1])]
        and event["data"] == hx(action.payload)
        and lab.call(APP, "records", event_id) == action.payload
        and decode(["bytes32", "bool"], lab.call(APP, "inspect", *args))
        == (event_id, True),
        "different effect",
    )
