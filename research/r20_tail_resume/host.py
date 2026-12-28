"""Read consistent, block-bound destination state from the trusted disposable RPC."""

import subprocess
import sys

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_catchup.progress import scope
from research.r20_frames import wire
from research.r20_large.transport import PREPARED
from research.r20_large_meter.evidence import ENVELOPE, point, read
from research.r20_resume.archive import CONTROLLER, DAY
from research.r20_resume.host import code, mine, preparation
from tools.r19.shs_cost import STATE, hx, raw


def view(rpc, ref, method, out="bytes32", types=(), args=()):
    sig = method + "(" + ",".join(types) + ")"
    data = hx(keccak(sig.encode())[:4] + encode(types, args))
    return read([out], raw(rpc("eth_call", {"to": CONTROLLER, "data": data}, ref)))[0]


def public_link(packet, pin):
    data = raw(packet["data"])
    check(data[:4] == keccak(b"prepare(bytes)")[:4], "wrong preparation")
    (body,) = read(["bytes"], data[4:])
    (link,), weights, prior, lo, hi = read(ENVELOPE, body)
    event = packet["event"]
    name, domain, bound, tag = event["topics"]
    (memo,) = read(["bytes"], raw(event["data"]))
    check(
        lo == 0
        and hi == 4
        and prior == b""
        and len(link[-1]) == 7
        and name == PREPARED
        and int(bound, 16) == hi
        and wire.tag(raw(domain), hi, memo, link) == raw(tag),
        "V34 tag",
    )
    check(
        hx(point(link[0])[0]) == pin["selectedRoot"]
        and hx(link[0][1][16]) == pin["scheduleRoot"],
        "selection",
    )
    return link, weights, memo, raw(domain), raw(tag)


def snapshot(rpc, pin, trace, packet):
    link, weights, _, domain, tag = public_link(packet, pin)
    tip = rpc("eth_getBlockByNumber", "latest", False)
    ref = tip["number"]

    def call(*args):
        return view(rpc, ref, *args)

    modules = []
    for row in trace["receipts"][:14]:
        runtime = code(rpc, row["contract"], ref)
        check(runtime == trace["runtime"][row["action"].split(".")[0]], "runtime")
        modules.append(raw(runtime))
    check(hx(keccak(b"".join(modules[:-1]))) == pin["modules"], "modules")
    front = call("frontier", STATE)
    latest = call("latest", STATE)
    through = call("supportedSlot", "uint64")
    registered = call("authorized", "bytes32", ["uint32"], [DAY])
    table = call("weightsHash", "bytes32", ["uint32"], [DAY])
    boot = call("bootstrap")
    progress = call("progress", "bytes32", ["bytes32", "uint8"], [domain, 4])
    check(
        front[-1] == latest[-1] == 34
        and front[0] == latest[0] == call("network")
        and hx(front[0]) == pin["network"]
        and hx(boot) == pin["bootstrap"]
        and registered == link[0][1][11]
        and table == keccak(weights)
        and progress == tag
        and call("lastHeight", "uint64") == latest[5],
        "active host",
    )
    if front[4] == 6024:
        check(
            scope(
                CONTROLLER,
                boot,
                front,
                latest,
                through,
                DAY,
                registered,
                weights,
                link,
                34,
            )
            == domain,
            "scope",
        )
    check(
        through == front[4] + 22
        and rpc("eth_getBlockByNumber", ref, False)["hash"] == tip["hash"],
        "support or changed block",
    )
    return {
        "chainId": int(rpc("eth_chainId"), 16),
        "verifierVersion": front[-1],
        "controller": {"address": CONTROLLER, "runtimeHash": hx(modules[-1])},
        "bootstrap": hx(boot),
        "network": hx(front[0]),
        "ethereumBlock": tip["hash"],
        "blockNumber": int(ref, 16),
        "publishedRoot": hx(latest[1]),
        "frontierRoot": hx(front[1]),
        "supportedSlot": through,
        "authorized": hx(registered),
        "weightsHash": hx(table),
        "scope": hx(domain),
        "stop": 4,
        "progress": hx(progress),
    }


def published(rpc, trace):
    """Check the three application roots separately from the verifier frontier."""
    ref = rpc("eth_blockNumber")

    def call(*args):
        return view(rpc, ref, *args)

    current = call("latest", STATE)
    head = call("frontier", STATE)
    check(call("lastHeight", "uint64") == current[5], "published height")
    for item in trace["publications"]:
        params = ("bytes32",), (raw(item["root"]),)
        receipt = call("observation", "bytes32", *params)
        permit = call("frontierReceipt", "bytes32", *params)
        expected = raw(item["commitment"])
        check(
            receipt == (expected if item["to"] <= current[4] else bytes(32)),
            "observation",
        )
        check(
            permit == (expected if item["to"] == head[4] else bytes(32)),
            "frontier receipt",
        )
    return (
        current,
        head,
        call("supportedSlot", "uint64"),
        call("authorized", "bytes32", ["uint32"], [DAY + 1]),
    )


def storage(rpc):
    return rpc("eth_getProof", CONTROLLER, [], "latest")["storageHash"]


def original(rpc, folder, trace, rows):
    with subprocess.Popen(
        [sys.executable, "-B", "-m", "research.r20_tail_resume.original", str(folder)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        for n, row in rows.items():
            data = bytes.fromhex(child.stdout.readline())
            if n == 118:
                prior = published(rpc, trace)
            rec = mine(rpc, row, data)
            child.stdin.write("mined\n")
            child.stdin.flush()
            if n == 118:
                break
        check(child.wait(timeout=20) == 0, "original process")
    check(prior == published(rpc, trace), "partial publication")
    return rec


def public_prepare(rpc):
    """Discover the unique most recent preparation by the controller's public logs."""
    events = rpc(
        "eth_getLogs",
        {
            "address": CONTROLLER,
            "topics": [PREPARED],
            "fromBlock": "0x0",
            "toBlock": "latest",
        },
    )
    check(events, "missing public preparation")
    event = max(events, key=lambda e: int(e["blockNumber"], 16))
    packet = preparation(rpc, event["blockNumber"])
    check(
        all(packet["event"][k] == event[k] for k in ("address", "topics", "data"))
        and rpc("eth_getBlockByNumber", event["blockNumber"], False)["hash"]
        == event["blockHash"],
        "event identity",
    )
    return packet
