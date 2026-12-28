"""Read a consistent public preparation and current progress at one pinned block."""

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_catchup.progress import scope
from research.r20_frames import wire
from research.r20_large.transport import PREPARED, envelope
from research.r20_large_meter.evidence import ENVELOPE, point, read
from research.r20_resume.archive import CONTROLLER, DAY
from research.r20_resume.host import code, preparation
from research.r20_tail_resume.host import view
from tools.r19.shs_cost import STATE, hx, raw


def packets(rpc, pin, count):
    logs = rpc(
        "eth_getLogs",
        {
            "address": CONTROLLER,
            "topics": [PREPARED],
            "fromBlock": "0x0",
            "toBlock": "latest",
        },
    )
    events = sorted(logs, key=lambda item: int(item["blockNumber"], 16))
    domain = events[-1]["topics"][1]
    active = [log for log in events if log["topics"][1] == domain]
    check(len(active) >= count, "missing preparation")
    result = []
    for event in active[:count]:
        packet = preparation(rpc, event["blockNumber"])
        check(
            all(packet["event"][k] == event[k] for k in ("address", "topics", "data")),
            "event binding",
        )
        if not result:
            body, weights, memo, context, tag = first_link(packet, pin)
        else:
            begin, end = pin["stops"][len(result) - 1 : len(result) + 1]
            data = envelope(wire.remaining(body, begin), weights, memo, begin, end)
            check(
                raw(packet["data"])
                == keccak(b"prepare(bytes)")[:4] + encode(["bytes"], [data]),
                "intermediate projection",
            )
            (memo,) = read(["bytes"], raw(event["data"]))
            tag = wire.tag(context, end, memo, body)
            check(
                event["topics"]
                == [PREPARED, domain, hx(end.to_bytes(32, "big")), hx(tag)],
                "intermediate tag",
            )
        result.append(packet)
    return result, body, weights, memo, context, tag


def first_link(packet, pin):
    data = raw(packet["data"])
    check(data[:4] == keccak(b"prepare(bytes)")[:4], "first selector")
    (body,) = read(["bytes"], data[4:])
    (link,), weights, empty, start, stop = read(ENVELOPE, body)
    event = packet["event"]
    (memo,) = read(["bytes"], raw(event["data"]))
    name, domain, word, tag = event["topics"]
    check(
        hx(point(link[0])[0]) == pin["selectedRoot"]
        and hx(link[0][1][16]) == pin["scheduleRoot"]
        and start == 0
        and stop == pin["stops"][0]
        and not empty
        and name == PREPARED
        and int(word, 16) == stop
        and wire.tag(raw(domain), stop, memo, link) == raw(tag),
        "first preparation",
    )
    return link, weights, memo, raw(domain), raw(tag)


def capture(rpc, pin, trace, count, inputs=None):
    if count:
        steps, link, weights, _, domain, tag = packets(rpc, pin, count)
    else:
        steps = []
        ((link,),) = read(ENVELOPE[:1], raw(inputs["fullLink"]))
        weights = raw(inputs["rows"])
        domain = raw(inputs["scope"])
        tag = bytes(32)
    tip = rpc("eth_getBlockByNumber", "latest", False)
    ref = tip["number"]

    def call(*args):
        return view(rpc, ref, *args)

    modules = []
    for row in trace["receipts"][:14]:
        runtime = code(rpc, row["contract"], ref)
        check(runtime == trace["runtime"][row["action"].split(".")[0]], "runtime")
        modules.append(raw(runtime))
    digest = hx(keccak(b"".join(modules[:-1])))
    check(digest == pin["modules"], "module bundle")
    front = call("frontier", STATE)
    latest = call("latest", STATE)
    through = call("supportedSlot", "uint64")
    registered = call("authorized", "bytes32", ["uint32"], [DAY])
    table = call("weightsHash", "bytes32", ["uint32"], [DAY])
    boot = call("bootstrap")
    stop, next_stop = [0, *pin["stops"]][count : count + 2]

    def progress(at):
        return call("progress", "bytes32", ["bytes32", "uint8"], [domain, at])

    current = progress(stop)
    check(
        front[-1] == latest[-1] == pin["verifierVersion"]
        and front[0] == latest[0] == call("network")
        and hx(front[0]) == pin["network"]
        and hx(boot) == pin["bootstrap"]
        and registered == link[0][1][11]
        and table == keccak(weights)
        and current == tag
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
                pin["verifierVersion"],
            )
            == domain,
            "scope",
        )
    result = {
        "chainId": int(rpc("eth_chainId"), 16),
        "verifierVersion": front[-1],
        "controller": {"address": CONTROLLER, "runtimeHash": hx(modules[-1])},
        "modules": digest,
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
        "stop": stop,
        "progress": hx(current),
    }
    if next_stop < len(link[-1]):
        result["nextProgress"] = hx(progress(next_stop))
    check(
        through == front[4] + 22
        and rpc("eth_getBlockByNumber", ref, False)["hash"] == tip["hash"],
        "support or changed block",
    )
    return result, steps
