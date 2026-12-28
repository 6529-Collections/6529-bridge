"""Check E264 to E304 with and without a competing table installation.

Use the sealed Day2 folder, signed pair and wrapper artifact directories,
sequence01.json, then a fresh output path. Each mode starts its own disposable
Prague chain. Update cost includes all successful post-E264 transactions.
The wrapper deployment and failed transactions are reported separately.
"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check, parse, u
from research.r20.day_one import report, totals
from research.r20.day_one_check import PLAN_KEY, ROSTER_KEY
from research.r20.model import OBS, START, ZERO, commitment
from research.r20.projection import flip
from research.r20_compact import replay
from research.r20_compact.source import make_link
from research.r20_native import day2
from tools.r19.daily_cost import chain, hx
from tools.r19.sepolia import calldata, raw
from tools.r19.shs_cost import ADVANCED, Lab

from .replay import DAY, NAME, REUSED, observed, table
from .sequence import SUPPORT, deploy
from .tables import columns, encoded_ids

WRAPPER = "PairDelivery"
RUNTIME = "0x10249da964e3bba073e9071a665e65c3156fcc26fd9bcb4946a3c5c7e784e741"
REFERENCE = "aa20510ce30076f0e9306f8481805005e998f2150efe2eeb0e619197afcf7ab8"
REALIZED = hx(keccak(b"Realized(uint64,bytes32,bytes32,bytes32)"))


def events(lab, logs, expected):
    receipt = lab.receipts[-1]
    check(len(logs) == len(expected), "event count")
    for i, (log, (topics, data)) in enumerate(zip(logs, expected, strict=True)):
        check(
            log["address"] == lab.addresses[NAME]
            and not log["removed"]
            and log["transactionHash"] == receipt["tx"]
            and log["blockHash"] == receipt["block"]
            and int(log["logIndex"], 16) == i
            and log["topics"] == topics
            and raw(log["data"]) == data,
            "different archive event",
        )
    receipt["events"] = [
        {"topics": x["topics"], "data": x["data"], "address": x["address"]}
        for x in logs
    ]


def deliver(loaded, artifacts, wrappers, baseline, preinstall):
    clock, pin, initial, lists, frames, paths = loaded
    (first, last) = [
        decode([OBS], raw(row["abi"]))[0] for row in baseline["observations"]
    ]
    selected, realized, through, root = last
    answer = encode([replay.STATE], [selected])
    metadata, rows = columns(lists[DAY])
    args = paths[264][PLAN_KEY], paths[264][ROSTER_KEY], rows
    link = make_link(clock, lists, frames, paths, 264, 304, installed=True)
    request = first[0][1], selected[1], DAY, *args, replay.evidence(link)
    reuse_log = ([REUSED, hx(u(DAY, 32)), hx(root), hx(metadata[0])], u(DAY - 1, 32))
    parent, target, terminal = [
        replay.describe(frames[n - 1])[1] for n in (319, 320, 327)
    ]
    check(
        realized == 320
        and through == 327
        and selected[10] == target
        and selected[1] == replay.describe(frames[303])[1]
        and root == selected[9]
        and metadata[:2] == (raw(baseline["pairs"]), raw(baseline["rows"])),
        "reference mismatch",
    )
    advance_logs = [
        ([REALIZED, hx(u(38, 32)), hx(selected[1])], parent + target),
        (
            [replay.SUPPORT, hx(u(40, 32)), hx(target), hx(terminal)],
            encode(["uint64"] * 5, [327, *SUPPORT[304]]),
        ),
        (
            [replay.REMEMBERED, hx(selected[1]), hx(commitment(last))],
            encode([OBS], [last]),
        ),
        ([ADVANCED, hx(selected[1]), hx(u(304, 32))], selected[2] + u(selected[6], 32)),
    ]

    with chain(timestamp=START // 1000) as rpc:
        lab = Lab(rpc, artifacts)
        deploy(lab, pin, initial)
        check(
            report(lab)["runtime"] == baseline["runtime"]
            and totals(lab.receipts) == baseline["setup"],
            "wrong archive deployment",
        )
        runtime = raw(baseline["runtime"][NAME])
        lab.out = wrappers
        lab.push(WRAPPER, "constructor", lab.addresses[NAME], runtime, pin)
        deployment = totals([lab.receipts[-1]])
        check(
            report(lab)["runtime"][WRAPPER] == RUNTIME
            and lab.call(WRAPPER, "runtime") == runtime
            and lab.call(WRAPPER, "bootstrap") == pin
            and lab.call(WRAPPER, "archive")
            == encode(["address"], [lab.addresses[NAME]]),
            "wrong wrapper",
        )
        point, support = replay.submit(
            lab,
            make_link(clock, lists, frames, paths, 0, 264),
            seat=1,
            contract=NAME,
            version=24,
        )
        check(
            point == first
            and support == SUPPORT[264]
            and totals([lab.receipts[-1]]) == baseline["start"],
            "wrong origin",
        )

        def state(installed, advanced):
            current = last if advanced else first
            check(
                lab.call(NAME, "latest") == encode([replay.STATE], [current[0]])
                and lab.call(NAME, "supportedSlot") == u(current[2], 32)
                and lab.call(NAME, "authorized", DAY) == root
                and lab.call(NAME, "table", DAY)
                == (table(lists[DAY], root, DAY - 1) if installed else ZERO * 6)
                and lab.call(NAME, "table", DAY - 1)
                == table(lists[DAY - 1], first[3], 0)
                and lab.call(NAME, "observation", first[0][1]) == commitment(first)
                and lab.call(NAME, "observation", selected[1])
                == (commitment(last) if advanced else ZERO)
                and lab.call(NAME, "observation", target) == ZERO,
                "unexpected state",
            )
            if installed:
                check(
                    lab.call(NAME, "identities", DAY) == encoded_ids(root, lists[DAY]),
                    "identity readout",
                )
            return {
                name: rpc("eth_getProof", addr, [], "latest")["storageHash"]
                for name, addr in lab.addresses.items()
            }

        before = state(False, False)
        preview_block = rpc("eth_blockNumber")
        data = calldata(lab.artifacts[WRAPPER], "deliver", request)
        check(len(raw(data)) <= 125000 and len(set(lab.users)) == 3, "delivery bounds")
        preview = rpc(
            "eth_call",
            {
                "from": lab.users[1],
                "to": lab.addresses[WRAPPER],
                "data": data,
                "gas": hex(16000000),
            },
            "latest",
        )
        check(
            raw(preview) == answer and before == state(False, False),
            "preview changed state",
        )
        charges = []
        if preinstall:
            _, logs = lab.push(NAME, "reuse", *args, seat=0)
            events(lab, logs, [reuse_log])
            charges.append(lab.receipts[-1])
            charges[-1]["storageAfter"] = state(True, False)
        else:
            for index, wrong, reason in (
                (5, flip(rows, 7), "InvalidWeights()"),
                (1, target, "WrongDestination()"),
            ):
                altered = request[:index] + (wrong,) + request[index + 1 :]
                lab.push(WRAPPER, "deliver", altered, seat=1, refused=reason)
                refused = lab.receipts[-1]
                refused["storageAfter"] = state(False, False)
                check(
                    before == refused["storageAfter"], "failed request changed storage"
                )
        reply, logs = lab.push(WRAPPER, "deliver", request, seat=2, preview=1)
        events(lab, logs, ([] if preinstall else [reuse_log]) + advance_logs)
        winner = lab.receipts[-1]
        charges.append(winner)
        after = state(True, True)
        check(
            reply == answer
            and winner["calldata"] == hx(keccak(raw(data)))
            and winner["sender"] == lab.users[2]
            and rpc("eth_getTransactionByHash", winner["tx"])["input"] == data,
            "different winner",
        )
        lab.push(WRAPPER, "deliver", request, seat=1, refused="Stale()")
        duplicate = lab.receipts[-1]
        duplicate["storageAfter"] = state(True, True)
        check(
            duplicate["sender"] == lab.users[1]
            and duplicate["calldata"] == winner["calldata"]
            and rpc("eth_getTransactionByHash", duplicate["tx"])["input"] == data
            and duplicate["storageAfter"] == after,
            "duplicate changed state",
        )
        observations = [observed(lab, x) for x in (first, last)]
        check(observations == baseline["observations"], "different observation")
        return dict(
            report(lab),
            observations=observations,
            before=before,
            after=after,
            wrapper=deployment,
            update=totals(charges),
            winner=totals([winner]),
            duplicate=totals([duplicate]),
            previewAt=int(preview_block, 16),
            previewFrom=lab.users[1],
            previewReturn=preview,
            table=hx(lab.call(NAME, "table", DAY)),
            identities=hx(lab.call(NAME, "identities", DAY)),
            addresses=lab.addresses,
            input=winner["calldata"],
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "artifacts", "wrappers", "reference", "output"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    raw_reference = a.reference.read_bytes()
    check(sha256(raw_reference).hexdigest() == REFERENCE, "wrong sequence")
    reference = parse(raw_reference)["separateQueries"]["304"]
    check(
        reference["full"]["observations"] == reference["candidate"]["observations"],
        "reference states differ",
    )
    loaded = day2.load(a.directory)
    results = {}
    for mode, pre in (("atomic", False), ("preinstalled", True)):
        result = deliver(loaded, a.artifacts, a.wrappers, reference["candidate"], pre)
        result["saved"] = {
            base: {
                k: reference[base]["update"][k] - result["update"][k]
                for k in ("bytes", "gas")
            }
            for base in ("full", "candidate")
        }
        results[mode] = result
        print(mode, result["winner"], result["update"], result["duplicate"], flush=True)
    check(
        all(
            results["atomic"][key] == results["preinstalled"][key]
            for key in (
                "runtime",
                "input",
                "before",
                "after",
                "observations",
                "identities",
                "table",
            )
        ),
        "different mode results",
    )
    output = dict(
        results,
        scope="Prague 31337 synthetic Day2, E264 to E304. Savings cover successful updates only.",
        profile=day2.PROFILE,
        bootstrap=hx(loaded[1]),
        sequence=REFERENCE,
        closed=day2.CLOSED,
        history=day2.BLOCKS,
        comparison={k: reference[k]["update"] for k in ("full", "candidate")},
    )
    with a.output.open("x", encoding="utf8", newline="\n") as f:
        json.dump(output, f, indent=2, sort_keys=True)
        f.write("\n")
    print(sha256(a.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
