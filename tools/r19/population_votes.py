"""Compare native BLS vote packets and EVM receipts for one synthetic epoch.

The roster root pin, committee draw and ordered inclusion log are test inputs.
The EVM checks native counted signatures and participation under those inputs.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from checked_schedule import stock_population, stock_votes
from finality.codec import h, hx, word
from reader.codec import blob, check, parse, u, uint

from . import population
from .daily_cost import chain
from .sepolia import ROOT, calldata
from .shs_cost import Lab

NAME = "PopulationVotes"
FIRST = 3208
EPOCH = FIRST // 8
REPORT = ["bytes32", "uint64", "uint64", "uint64", "uint32", "uint32"]


def block(view, network, slot):
    return h("StockVotes.Block.v1", network, view.root, slot)


def link(inclusion, wire, tail):
    return keccak(word(inclusion) + keccak(wire) + tail)


def bind(items):
    """Pin the synthetic sequence without trusting an arbitrary submission order."""
    tail = bytes(32)
    proofs = []
    for item in reversed(items):
        proofs.append((*item, tail))
        tail = link(*item[:2], tail)
    return tail, list(reversed(proofs))


def member_data(view, slot):
    return b"".join(u(i, 2) + view.row(i) for group in slot for i in group)


def packet(view, network, source, target, raw, groups, absent, doubled):
    indices = [i for group in groups for i in group]
    check(raw["indices"] == indices, "different native draw")
    slot = uint(raw["slot"])
    head = block(view, network, slot)
    vote = u(slot) + head + u(EPOCH - 1) + source + u(EPOCH) + target + view.root
    digest = h("ChainVote.v1", network, slot, head, EPOCH - 1, source, EPOCH, target, view.root)
    counts = [0 if i == absent else 2 if i == doubled else 1 for i in indices]
    unsigned = vote + u((1 << len(groups)) - 1, 2) + u(len(indices), 4) + b"".join(u(c, 2) for c in counts)
    wire = blob(raw["wire"], len(unsigned) + 96)
    check(
        wire[:-96] == unsigned and blob(raw["digest"]) == digest and raw["included"] == slot + 1,
        "wrong canonical item",
    )
    points = blob(raw["points"], 144 * len(indices))
    for j, index in enumerate(indices):
        compressed = points[144 * j : 144 * j + 48]
        check(h("KeyId.v1", 4, keccak(compressed)) == view.row(index)[:32], "different committee key")
    return slot + 1, wire, member_data(view, groups), points, blob(raw["affine"], 192)


def prepare(view, native, doc):
    """Recompute committee assignments and independently reconstruct each vote."""
    stock_population.validate(native, view.size)
    network = blob(native["network"])
    source = block(view, network, FIRST - 8)
    target = block(view, network, FIRST)
    check(
        doc["synthetic"] is True
        and doc["keys"] == view.size
        and blob(doc["network"]) == network
        and doc["seed"] == native["seed"]
        and doc["firstSlot"] == FIRST
        and blob(doc["root"]) == view.root
        and blob(doc["source"]) == source
        and blob(doc["target"]) == target,
        "different starting inputs",
    )
    groups = native["committees"]
    seats = [i for slot in groups[:7] for group in slot for i in group if view.row(i)[72] == 2]
    weight, absent = min((population.entry(view.row(i))[2], i) for i in seats)
    doubled = next(i for i in seats if i != absent)
    check(
        (absent, weight, doubled) == (doc["absent"], doc["absentWeight"], doc["doubled"]),
        "different selected signers",
    )
    duties = [FIRST + j for j, slot in enumerate(groups) if any(i != absent for g in slot for i in g)]
    check(
        [v["slot"] for v in doc["items"]] == duties and doc["minimumVote"] == native["minimumVote"],
        "different duties",
    )
    items = [
        packet(view, network, source, target, v, groups[v["slot"] - FIRST], absent, doubled)
        for v in doc["items"]
    ]
    repeated = next(item for item, v in zip(items, doc["items"], strict=True) if doubled in v["indices"])
    log, proofs = bind([*items, (FIRST + 9, *repeated[1:])])
    context = (
        network,
        view.root,
        view.header,
        source,
        target,
        [keccak(member_data(view, slot)) for slot in groups],
        log,
    )
    return context, proofs


def bits(lab, n):
    words = b"".join(lab.call(NAME, "seen", i)[::-1] for i in range((n + 255) // 256))
    length = (n + 7) // 8
    check(not any(words[length:]), "extra participation bits")
    return hx(words[:length])


def submit(lab, proof, sender):
    """Match both simulations and the mined log, including duplicate credits."""
    answer, logs = lab.push(NAME, "consume", proof, seat=sender, preview=3 - sender)
    report = decode(REPORT, answer)
    digest, added, _, _, first, credited = report
    (event,) = logs
    topic = keccak(b"Included(uint64,bytes32,uint64,uint32,uint32)")
    check(
        event["address"] == lab.addresses[NAME]
        and event["topics"] == [hx(topic), hx(word(proof[0])), hx(digest)]
        and event["data"] == hx(word(added) + word(first) + word(credited)),
        "different inclusion receipt",
    )
    return report


def verify_case(lab, view, native, doc):
    context, proofs = prepare(view, native, doc)
    runtime, _ = lab.push(NAME, "constructor", context)
    minimum = doc["minimumVote"]
    for weight, expected in [
        (minimum - 1, False),
        (minimum, True),
        (doc["timely"], doc["justifiedBefore"]),
        (doc["total"], doc["justifiedAfter"]),
    ]:
        check(lab.call(NAME, "sufficient", weight) == word(int(expected)), "different strict threshold")
    first = credited = 0
    for i, (packet, proof) in enumerate(zip(doc["items"], proofs[:-1], strict=True)):
        report = submit(lab, proof, 1 + i % 2)
        check(
            report
            == (
                blob(packet["digest"]),
                packet["delta"],
                packet["current"],
                packet["previous"],
                packet["first"],
                packet["credited"],
            ),
            "different native vote outcome",
        )
        check(
            bits(lab, view.size) == packet["bits"] and lab.call(NAME, "remaining") == proof[-1],
            "different participation or tail",
        )
        first += report[4]
        credited += report[5]
        lab.receipts[-1].update(
            slot=packet["slot"], itemBytes=len(proof[1]), added=report[1], counted=report[5]
        )
    bills = lab.receipts[1:]
    check(first == view.size - 1 == doc["first"] and credited == doc["credited"], "wrong participant count")
    check(
        lab.call(NAME, "total") == word(doc["total"])
        and lab.call(NAME, "timely") == word(doc["timely"])
        and doc["total"] == view.header[4] - doc["absentWeight"] == doc["timely"] + doc["late"],
        "wrong carried weight",
    )
    # A second inclusion of an item in a later block still verifies its
    # signature. Every positive count now names an already consumed bit.
    repeated = submit(lab, proofs[-1], 1)
    original = next(item for item in doc["items"] if doc["doubled"] in item["indices"])
    check(
        repeated == (blob(original["digest"]), 0, 0, doc["total"], 0, 0)
        and bits(lab, view.size) == doc["bits"]
        and lab.call(NAME, "remaining") == bytes(32),
        "repeat changed participation",
    )
    replay = calldata(lab.artifacts[NAME], "consume", proofs[-1])
    lab.rpc(
        "eth_call",
        dict(to=lab.addresses[NAME], data=replay),
        "latest",
        expected_error=hx(keccak(b"BadOrder()")[:4]),
    )
    return dict(
        keys=view.size,
        root=hx(view.root),
        runtimeHash=hx(keccak(runtime)),
        deployment=lab.receipts[0]["gas"],
        packets=len(bills),
        first=first,
        credited=credited,
        committees=native["k"],
        minimum=minimum,
        timely=doc["timely"],
        late=doc["late"],
        total=doc["total"],
        absent=doc["absent"],
        nativeBytes=sum(b["itemBytes"] for b in bills),
        dataBytes=sum(b["size"] for b in bills),
        maxBytes=max(b["size"] for b in bills),
        gas=sum(b["gas"] for b in bills),
        maxGas=max(b["gas"] for b in bills),
        repeatGas=lab.receipts[-1]["gas"],
        receipts=lab.receipts,
    )


def benchmark(directory, archive, artifacts):
    samples = {n: population.load(directory, n) for n in population.SIZES}
    roots = b"".join(v.root for v, _ in samples.values())
    check(sha256(roots).hexdigest() == population.ROOTS_SHA256, "unrecognized synthetic root set")
    cases = []
    for size in stock_votes.SIZES:
        doc = parse((archive / f"{size}.json").read_bytes())
        with chain() as rpc:
            result = verify_case(Lab(rpc, artifacts), *samples[size], doc)
        cases.append(result)
        print(
            *(
                result[k]
                for k in (
                    "keys",
                    "packets",
                    "first",
                    "credited",
                    "nativeBytes",
                    "dataBytes",
                    "gas",
                    "maxGas",
                    "timely",
                    "late",
                    "total",
                    "minimum",
                )
            ),
            flush=True,
        )
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="public stock population export directory")
    parser.add_argument("votes", type=Path, help="public stock vote export directory")
    parser.add_argument("--artifacts", type=Path, default=ROOT / "work/population-vote-out")
    parser.add_argument("--output", type=Path, help="new local receipt log")
    args = parser.parse_args()
    print("keys packets first credited nativeBytes dataBytes gas maxGas timely late total minimum")
    result = benchmark(args.directory, args.votes, args.artifacts)
    if args.output:
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(result, out, indent=2)
            out.write("\n")


if __name__ == "__main__":
    main()
