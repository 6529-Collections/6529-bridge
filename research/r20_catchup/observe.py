"""Reconstruct the three destination views available to a replacement relay."""

import json
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_large.transport import PREPARED, envelope
from research.r20_large_meter.evidence import ENVELOPE, read
from research.r20_resume.archive import CONTROLLER, DAY, payload
from research.r20_resume.host import code, mine
from tools.r19.daily_cost import chain
from tools.r19.shs_cost import STATE, hx, raw

from .progress import scope

RACE = "670e5b9f8613be47a644414eede1b0532c22e913a74a72e62238edff556577e6"
FIX = 6024
SELECTED = 6064


def capture(rpc, folder, run):
    check(int(rpc("eth_chainId"), 16) == 31337, "local chain")
    result = {"run": RACE}

    def view(method, types=(), args=(), out="bytes32"):
        sig = method + "(" + ",".join(types) + ")"
        packet = hx(keccak(sig.encode())[:4] + encode(types, args))
        reply = rpc("eth_call", {"to": CONTROLLER, "data": packet}, ref)
        return read([out], raw(reply))[0]

    def day(method):
        return view(method, ["uint32"], [DAY])

    for row in run["receipts"]:
        msg = payload(folder, row)
        rc = mine(rpc, row, msg)
        n = row["number"]
        if n < 118:
            continue
        check(row["to"] == CONTROLLER, "destination")
        tx = {"to": CONTROLLER, "data": hx(msg), "value": "0"}
        ref = rc["blockNumber"]
        if n == 118:
            check(
                row["accepted"]
                and row["seat"] == 1
                and msg[:4] == keccak(b"prepare(bytes)")[:4],
                "preparer",
            )
            (log,) = rc["logs"]
            check(
                log["address"] == CONTROLLER and log["topics"][0] == PREPARED, "event"
            )
            _, frame, word, tag = map(raw, log["topics"])
            stop = int.from_bytes(word, "big")
            (data,) = read(["bytes"], msg[4:])
            (link,), weights, empty, begin, bound = read(ENVELOPE, data)
            (memo,) = read(["bytes"], raw(log["data"]))
            check(
                begin == 0 and bound == stop == 4 and empty == b"" and memo,
                "first four",
            )
            check(
                tag
                == keccak(
                    encode(["bytes32", "uint8", "bytes32"], [frame, stop, keccak(memo)])
                ),
                "tag",
            )
            result["preparation"] = {
                **tx,
                "event": {k: log[k] for k in ("address", "topics", "data")},
            }
            final = envelope(link, weights, memo, stop, 8)
        if n in (118, 121, 128):
            front = view("frontier", out=STATE)
            app = view("latest", out=STATE)
            through = view("supportedSlot", out="uint64")
            progress = view("progress", ["bytes32", "uint8"], [frame, stop])
            controller = code(rpc, CONTROLLER, ref)
            check(
                front[0] == app[0] == view("network")
                and front[-1] == app[-1] == 32
                and day("weightsHash") == keccak(weights)
                and progress == tag
                and controller == run["runtime"]["R20Medium"],
                "pin",
            )
            if n < 128:
                check(
                    scope(
                        CONTROLLER,
                        view("bootstrap"),
                        front,
                        app,
                        through,
                        DAY,
                        day("authorized"),
                        weights,
                        link,
                        32,
                    )
                    == frame,
                    "context",
                )
            hidden = n == 118
            check(
                (front[4], app[4], through)
                == (
                    FIX if n < 128 else SELECTED,
                    264 if hidden else front[4],
                    front[4] + 23,
                ),
                "unexpected progress",
            )
            check(
                row["seat"] == {118: 1, 121: 0, 128: 2}[n] and row["accepted"],
                "submitters",
            )
            label = {118: "before", 121: "afterFix", 128: "afterAdvance"}[n]
            result[label] = {
                "chainId": 31337,
                "verifierVersion": 32,
                "controller": {"address": CONTROLLER, "runtimeHash": controller},
                "bootstrap": hx(view("bootstrap")),
                "network": hx(front[0]),
                "ethereumBlock": rc["blockHash"],
                "blockNumber": n,
                "publishedRoot": hx(app[1]),
                "frontierRoot": hx(front[1]),
                "supportedSlot": through,
                "authorized": hx(day("authorized")),
                "weightsHash": hx(day("weightsHash")),
                "scope": hx(frame),
                "stop": stop,
                "progress": hx(progress),
            }
        if n == 123:
            check(
                not row["accepted"]
                and row["refused"] == "BadSequence()"
                and msg[:4] == keccak(b"catchUp(bytes,bytes)")[:4]
                and read(["bytes", "bytes"], msg[4:])[0] == final,
                "old ancestry",
            )
            result["staleCatchUp"] = tx
        if n == 128:
            check(
                msg == keccak(b"advance(bytes)")[:4] + encode(["bytes"], [final]),
                "changed evidence",
            )
            result["advance"] = tx
    return result


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    data = (args.folder / "run.json").read_bytes()
    check(sha256(data).hexdigest() == RACE and not args.output.exists(), "trial inputs")
    with chain(timestamp=1792454400) as rpc:
        result = capture(rpc, args.folder, json.loads(data))
    body = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    with args.output.open("xb") as dest:
        dest.write(body)
    print(sha256(body).hexdigest())


if __name__ == "__main__":
    main()
