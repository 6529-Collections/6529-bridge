"""Replay a sealed trace with a new SDK process at each final delivery step."""

import argparse
import subprocess
import sys
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20.model import START
from research.r20_catchup.progress import scope
from research.r20_frames import wire
from research.r20_large.transport import envelope
from research.r20_large_meter.evidence import ENVELOPE, read
from research.r20_resume.__main__ import receipt, save, simulate
from research.r20_resume.archive import CONTROLLER, DAY, payload
from research.r20_resume.host import mine
from research.r20_tail_resume.archive import load
from research.r20_tail_resume.host import published, storage
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import STATE, hx, raw

from .archive import VERSIONS, case, profile
from .host import capture
from .relay import Host, controls, decision, execute, files

NATIVE = "4a02f46dd1a487cbbd00924275102408174bf3be1e16555e861735a82bf5afc5"
LARGE = "ff2f9c79f60b308a6f10bc9e64af5677436ebd280adfa2f9a10ebfceb4302f5a"


def original(rpc, folder, stamp, trace, rows, last):
    cmd = [
        sys.executable,
        "-B",
        str(Path(__file__).with_name("original.py")),
        str(folder),
        stamp,
        str(last),
    ]
    with subprocess.Popen(
        cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as child:
        for n, row in rows.items():
            data = bytes.fromhex(child.stdout.readline())
            if n == last:
                prior = published(rpc, trace)
            rec = mine(rpc, row, data)
            child.stdin.write("mined\n")
            child.stdin.flush()
            if n == last:
                break
        check(child.wait(timeout=20) == 0, "prefix worker")
    if row["action"].endswith(".prepare"):
        check(published(rpc, trace) == prior, "premature publication")
    return receipt(rec)


def offer(rpc, pin, trace, n, inputs):
    current, packets = capture(rpc, pin, trace, n, inputs)
    again, matched = capture(rpc, pin, trace, n, inputs)
    check(current == again and packets == matched, "inconsistent host")
    public = packets[0] if n == 1 else packets
    if not n:
        public = {k: inputs[k] for k in ("fullLink", "rows")}
    return {"pin": pin, "preparation": public, "initial": current, "recheck": again}


def compare(call, data, number, link, native, method):
    start = call["initial"]["stop"]
    stop = min(call["pin"]["stops"][number], len(link[-1]))
    records = call["preparation"]
    if start:
        previous = records[-1] if isinstance(records, list) else records
        (memo,) = read(["bytes"], raw(previous["event"]["data"]))
    else:
        memo = b""
    projected = wire.remaining(link, start)
    values = [envelope(projected, raw(native["rows"]), memo, start, stop)]
    if method == "catchUp":
        values.append(raw(call["path"]))
    types = ["bytes"] * len(values)
    sig = method + "(" + ",".join(types) + ")"
    expected = keccak(sig.encode())[:4] + encode(types, values)
    check(data == expected, "independent signed projection differs")


def replay(base, sdk, work, key, native, large_build, seats):
    group, mode = key.split("/")
    trace, rows, pin, folder, stamp = case(
        base, group, mode, large_build, version=sdk.version, seats=seats
    )
    check(
        native["archives"][key] == stamp and native["anchor"] == pin["bootstrap"],
        "unqualified trace",
    )
    ((link,),) = read(ENVELOPE[:1], raw(native["fullLink"]))
    check(len(link[-1]) == 7, "terminal length")
    domain = scope(
        CONTROLLER,
        raw(pin["bootstrap"]),
        (None, raw(pin["frontierRoot"])),
        (),
        6046,
        DAY,
        link[0][1][11],
        raw(native["rows"]),
        link,
        sdk.version,
    )
    inputs = {**native, "scope": hx(domain)}
    steps = [
        n
        for n, row in rows.items()
        if row["accepted"]
        and row["action"].split(".")[-1] in ("prepare", "catchUp", "advance")
    ][-len(pin["stops"]) :]
    # The race starts with a lost preparer. For every other case, generate
    # even the first request from independent native input.
    race = mode == "race"
    index = int(race)
    cut = steps[0] if race else max(n for n in rows if n < steps[0])
    transactions = []
    checks = {}
    with chain(timestamp=START // 1000) as rpc:
        actors = rpc("eth_accounts")
        prefix = original(rpc, folder, stamp, trace, rows, cut)
        if race:
            pin["operator"] = actors[2]
            before = offer(rpc, pin, trace, 1, inputs)
            check(
                before["initial"]["publishedRoot"] == pin["previousRoot"],
                "previous publication",
            )
            decision(sdk, before, 7)
            checks["initialStatus"] = "need-ancestry"
            transactions.append(prefix)
        for n, row in rows.items():
            if n <= cut:
                continue
            if n not in steps:
                old = storage(rpc)
                result = receipt(mine(rpc, row, payload(folder, row)))
                if result["status"]:
                    check(
                        race and row["action"].endswith(".publishFix"),
                        "unexpected successful call",
                    )
                    published(rpc, trace)
                    after = offer(rpc, pin, trace, 1, inputs)
                    check(
                        after["initial"]["publishedRoot"] == pin["frontierRoot"],
                        "competitor",
                    )
                    transactions.append(result)
                else:
                    check(storage(rpc) == old, "refused request wrote state")
                    if n > steps[-1]:
                        transactions.append(result)
                continue
            actor = actors[2 if (len(steps) - index) % 2 else 1]
            active = {**pin, "operator": actor}
            nonce = int(rpc("eth_getTransactionCount", actor, "latest"), 16)
            prior = published(rpc, trace)
            call = offer(rpc, active, trace, index, inputs)
            stop = min(pin["stops"][index], len(link[-1]))
            final = stop == len(link[-1])
            method = "prepare" if not final else ("advance" if race else "catchUp")
            if method == "catchUp":
                decision(sdk, call, stop)
                call["path"] = native["paths"][str(pin["previousHeight"])]
            if race:
                checks["declined"] = controls(sdk, call, stop)
                switched = decision(
                    sdk, {**before, "recheck": after["recheck"]}, stop, "advance"
                )
            check(
                call["recheck"] == capture(rpc, active, trace, index, inputs)[0],
                "stale before planning",
            )
            candidate = decision(sdk, call, stop, method)
            compare(call, candidate, index, link, native, method)
            check(
                candidate == payload(folder, row) and actor == row["sender"],
                "archived request",
            )
            if race:
                check(
                    candidate == switched and actor != prefix["sender"],
                    "different replacement",
                )
                checks["offer"] = save(work, "offer.json", call)
            output = simulate(rpc, actor, candidate)
            check(
                hx(keccak(output)) == row["returnHash"]
                and call["recheck"] == capture(rpc, active, trace, index, inputs)[0],
                "simulation or reread",
            )
            accepted = receipt(mine(rpc, row, candidate))
            check(accepted["status"] == 1, "failed delivery")
            post = offer(rpc, active, trace, index, inputs)
            reason = "already-published" if final else "already-prepared"
            decision(sdk, {**call, "recheck": post["recheck"]}, stop, reason=reason)
            decision(sdk, post, stop, reason=reason)
            if final:
                app, head, through, _ = published(rpc, trace)
                check(
                    app == head
                    and hx(app[1]) == pin["selectedRoot"]
                    and encode([STATE], [app]) == output
                    and through == 6086,
                    "publication",
                )
                if race:
                    execute(sdk, {**post, "recheck": call["initial"]}, True)
                    checks["observations"] = save(
                        work,
                        "observations.json",
                        {
                            "run": stamp,
                            "preparation": call["preparation"],
                            "before": before["initial"],
                            "afterFix": after["initial"],
                            "afterAdvance": post["initial"],
                        },
                    )
            else:
                check(prior == published(rpc, trace), "intermediate publication")
            delta = int(rpc("eth_getTransactionCount", actor, "pending"), 16) - nonce
            check(delta == 1 and rpc("eth_blockNumber") == hex(n), "duplicate delivery")
            transactions.append(
                {
                    **accepted,
                    "method": method,
                    "start": call["initial"]["stop"],
                    "stop": stop,
                    "bytes": len(candidate),
                    "digest": hx(keccak(candidate)),
                    "nonceDelta": delta,
                    "suppression": reason,
                }
            )
            index += 1
        check(
            index == len(steps) and rpc("eth_blockNumber") == hex(max(rows)),
            "missing request",
        )
        last = offer(rpc, active, trace, index - 1, inputs)
        decision(sdk, last, 7, reason="already-published")
    return {
        "run": stamp,
        "count": len(rows),
        "selected": pin["selectedRoot"],
        "checks": checks,
        "transactions": transactions,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "native", "sdk", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--large-build", type=Path)
    parser.add_argument("--case", action="append")
    parser.add_argument("--version", type=int, choices=VERSIONS, default=35)
    parser.add_argument("--seats", type=int, choices=(256, 1024))
    args = parser.parse_args()
    seats = args.seats or (1024 if args.large_build else 256)
    profile(args.base, args.version, seats, args.large_build)
    if args.version == 35:
        digest = LARGE if seats == 1024 else NATIVE
    else:
        pins = parse(Path(__file__).with_name("links.json").read_bytes())
        digest = pins[str(args.version)][str(seats)]
    native = load(args.native, digest)
    sdk = args.sdk.resolve()
    work = args.output
    work.mkdir()
    compiled = files(sdk)
    cases = {}
    host = Host(sdk, args.version)
    for key in args.case or sorted(
        native["archives"], key=lambda k: not k.startswith("race")
    ):
        check(
            key in native["archives"] and key not in cases,
            "unrecognized or duplicate case",
        )
        item = replay(args.base, host, work, key, native, args.large_build, seats)
        check(files(sdk) == compiled, "changed SDK")
        cases[key] = item
        print(key, save(work, key.replace("/", "-") + ".json", item), flush=True)
    report = {
        "trustedLocalRpc": True,
        "chainId": 31337,
        "derived": digest,
        "version": args.version,
        "seats": seats,
        "sdk": compiled,
        "cases": cases,
    }
    print("report", save(work, "report.json", report))


if __name__ == "__main__":
    main()
