"""Validate mined requests and query a single pinned height on the lab host."""

import subprocess
import sys
import time

import rlp
from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20.local import advance_time
from research.r20_large_meter.evidence import ENVELOPE, point, read
from tools.r19.shs_cost import STATE, hx, raw

from .archive import CONTROLLER, DAY, PREPARE

# The sealed V29 layout places the observed epoch mapping in slot 26.
# For T = 760 the four overlap epochs are T - 7 through T - 4.
OBSERVED_SLOT = 26
OVERLAP = range(753, 757)


def mined_transaction(rpc, receipt, expected_height, txid):
    """Read the single-request lab block even while the tx pool still shows pending."""
    number = hex(expected_height)
    check(
        receipt["transactionHash"] == txid
        and receipt["blockNumber"] == number
        and receipt["transactionIndex"] == "0x0"
        and receipt["blockHash"] is not None,
        "unexpected receipt location",
    )
    block = rpc("eth_getBlockByNumber", number, True)
    check(
        block is not None
        and block["number"] == number
        and block["hash"] == receipt["blockHash"]
        and len(block["transactions"]) == 1,
        "unexpected mined block",
    )
    settled = block["transactions"][0]
    check(
        settled["hash"] == txid
        and settled["blockNumber"] == number
        and settled["transactionIndex"] == "0x0"
        and settled["blockHash"] == block["hash"],
        "wrong transaction in mined block",
    )
    return settled


def mine(rpc, row, data):
    n = row["number"]
    check(hx(keccak(data)) == row["calldata"], "unexpected request")
    height = int(rpc("eth_blockNumber"), 16)
    if height == n - 2:
        advance_time(rpc, row["timestamp"])
    check(int(rpc("eth_blockNumber"), 16) == n - 1, "height")
    actor = rpc("eth_accounts")[row["seat"]]
    check(actor == row["sender"] and row["to"] in (CONTROLLER, None), "caller")
    tx = {"value": "0x0", "data": hx(data), "gas": hex(16000000)}
    tx["from"] = actor
    if row["to"]:
        tx["to"] = row["to"]
    txid = rpc("eth_sendTransaction", tx)
    for _ in range(100):
        receipt = rpc("eth_getTransactionReceipt", txid)
        if receipt is not None:
            break
        time.sleep(0.02)
    check(receipt is not None, "unmined")
    settled = mined_transaction(rpc, receipt, n, txid)
    check(
        settled["hash"] == receipt["transactionHash"] == txid
        and settled["blockHash"] == receipt["blockHash"]
        and settled["from"] == receipt["from"] == actor
        and settled["to"] == receipt["to"] == row["to"]
        and settled["input"] == tx["data"]
        and settled["value"] == "0x0"
        and int(settled["gas"], 16) == 16_000_000
        and int(settled["nonce"], 16) == row["nonce"],
        f"input {n}",
    )
    logs = [
        (raw(i["address"]), [raw(t) for t in i["topics"]], raw(i["data"]))
        for i in receipt["logs"]
    ]
    check(
        int(receipt["status"], 16) == int(row["accepted"])
        and int(receipt["blockNumber"], 16) == n
        and receipt["contractAddress"] == row["contract"]
        and int(receipt["gasUsed"], 16) == row["gas"]
        and hx(keccak(rlp.encode(logs))) == row["logsHash"],
        f"receipt {n}",
    )
    return receipt


def publication(rpc, pins):
    eth = rpc("eth_getBlockByNumber", "latest", False)
    ref = eth["number"]

    def view(sig, *args):
        msg = keccak(sig.encode())[:4] + b"".join(args)
        return raw(rpc("eth_call", {"to": CONTROLLER, "data": hx(msg)}, ref))

    result = {
        "lastHeight": view("lastHeight()"),
        "latest": view("latest()"),
        "end": int.from_bytes(view("supportedSlot()"), "big"),
        "nextDay": view("authorized(uint32)", (DAY + 1).to_bytes(32, "big")),
        "observation": view("observation(bytes32)", raw(pins["selectedRoot"])),
        "tags": [
            rpc(
                "eth_getStorageAt",
                CONTROLLER,
                hx(keccak(encode(["uint64", "uint256"], [e, OBSERVED_SLOT]))),
                ref,
            )
            for e in OVERLAP
        ],
    }
    return eth, view, result


def start(rpc, folder, run, pins):
    with subprocess.Popen(
        [sys.executable, "-B", "-m", "research.r20_resume.original", str(folder)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as worker:
        for row in run["receipts"]:
            n = row["number"]
            data = bytes.fromhex(worker.stdout.readline())
            if n == PREPARE:
                prior = publication(rpc, pins)[2]
            mine(rpc, row, data)
            worker.stdin.write("mined\n")
            worker.stdin.flush()
            if n == PREPARE:
                break
        check(worker.wait(timeout=20) == 0, "original caller")
    check(
        prior == publication(rpc, pins)[2] and prior["observation"] == bytes(32),
        "partial publication",
    )
    return prior


def overlap_masks(run):
    # There is one 256-bit word of actual participation in this fixture.
    lookback = run["eligibility"][-1]["lookback"]
    check(len(lookback) == len(OVERLAP), "overlap count")
    return [
        hx(keccak(encode(["uint8", "uint256[4]"], [32, [int(bits, 16), 0, 0, 0]])))
        for bits in lookback
    ]


def code(rpc, address, ref):
    return hx(keccak(raw(rpc("eth_getCode", address, ref))))


def preparation(rpc, ref):
    block = rpc("eth_getBlockByNumber", ref, True)
    (tx,) = block["transactions"]
    rec = rpc("eth_getTransactionReceipt", tx["hash"])
    (event,) = rec["logs"]
    check(
        rec["status"] == "0x1"
        and tx["blockNumber"] == rec["blockNumber"] == event["blockNumber"] == ref
        and rec["transactionHash"] == tx["hash"]
        and tx["to"] == rec["to"] == event["address"] == CONTROLLER
        and tx["value"] == "0x0"
        and tx["blockHash"] == rec["blockHash"] == event["blockHash"] == block["hash"]
        and event["transactionHash"] == tx["hash"]
        and not event["removed"],
        "preparation receipt",
    )
    return {
        "to": tx["to"],
        "value": "0",
        "data": tx["input"],
        "event": {k: event[k] for k in ("address", "topics", "data")},
    }


def snapshot(rpc, pins, run, tag):
    eth, view, pub = publication(rpc, pins)
    ref = eth["number"]
    for row in run["receipts"][:14]:
        check(
            code(rpc, row["contract"], ref)
            == run["runtime"][row["action"].split(".")[0]],
            "runtime",
        )
    old = decode([STATE], pub["latest"])[0]
    check(
        view("schedule(uint256)", (19).to_bytes(32, "big"))
        == raw(pins["scheduleRoot"]),
        "schedule table",
    )
    # effectiveRule only exposes slots already covered by the verifier.
    if pub["end"] >= 6064:
        check(
            view("effectiveRule(uint64)", (6064).to_bytes(32, "big"))
            == encode(["uint32", "bytes32"], [20, raw(pins["scheduleRoot"])]),
            "source schedule",
        )
    result = {
        "chainId": int(rpc("eth_chainId"), 16),
        "verifierVersion": old[-1],
        "controller": {
            "address": CONTROLLER,
            "runtimeHash": code(rpc, CONTROLLER, ref),
        },
        "network": hx(view("network()")),
        "bootstrap": hx(view("bootstrap()")),
        "acceptedRoot": hx(old[1]),
        "supportedSlot": pub["end"],
        "day": DAY,
        "authorized": hx(view("authorized(uint32)", DAY.to_bytes(32, "big"))),
        "weightsHash": hx(view("weightsHash(uint32)", DAY.to_bytes(32, "big"))),
        "ethereumBlock": eth["hash"],
        "blockNumber": int(ref, 16),
        "tag": tag,
        "prepared": bool(int.from_bytes(view("prepared(bytes32)", raw(tag)), "big")),
    }
    check(
        rpc("eth_getBlockByNumber", ref, False)["hash"] == eth["hash"], "unstable read"
    )
    return result


def prepare_offer(rpc, run, pins, ref):
    prior = preparation(rpc, ref)
    data = raw(prior["data"])
    check(data[:4] == keccak(b"prepare(bytes)")[:4], "wrong method")
    links, weights, memo, start, stop = read(ENVELOPE, read(["bytes"], data[4:])[0])
    (link,) = links
    fields = link[0][1]
    check(
        hx(point(link[0])[0]) == pins["selectedRoot"]
        and (start, stop, memo) == (0, 4, b""),
        "selected point",
    )
    check(fields[1] == 20 and hx(fields[-1]) == pins["scheduleRoot"], "schedule")
    tag = prior["event"]["topics"][3]
    first = snapshot(rpc, pins, run, tag)
    again = snapshot(rpc, pins, run, tag)
    check(
        first == again
        and first["prepared"]
        and first["supportedSlot"] == 6047
        and first["authorized"] == hx(fields[11])
        and first["weightsHash"] == hx(keccak(weights)),
        "recheck",
    )
    check(
        all(
            first[k] == v
            for k, v in pins.items()
            if k not in ("selectedRoot", "scheduleRoot")
        ),
        "initial state",
    )
    return {
        "pins": pins,
        "preparation": prior,
        "initial": first,
        "recheck": again,
        "stop": 8,
    }
