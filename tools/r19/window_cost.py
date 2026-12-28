"""Replay the eight-update local histories. An optional alternate sender can
rebuild the next job using the same verified, already signed inputs. Neither
the verifier nor any signing requirement changes on handover.
"""

import argparse
from dataclasses import dataclass
import json
from time import perf_counter

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from . import block_readings, native_daily
from .certified_standing import APP, FEED
from .daily_cost import artifact, chain, hx, send
from .sepolia import ROOT, calldata, raw
from .validator_window import COUNT


@dataclass(frozen=True)
class Job:
    number: int
    update: str
    request: str
    expected: str
    result: str
    label: str
    score: int


def build(metric, expected):
    creation = (ROOT / "fixtures/r19/lean-xmss/init.bin").read_bytes()
    daily = metric == "daily"
    feed = artifact("NativeDaily" if daily else "ValidatorWindow")
    reader = artifact("DailyWallet" if daily else "WindowReader")
    jobs = []
    if daily:
        data = native_daily.FIXTURE.read_bytes()
        start, steps = decode(native_daily.TYPES, data)
        check(native_daily.pin(start) == expected and encode(native_daily.TYPES, [start, steps]) == data,
              "unexpected daily history")
        for day, header, vote, address, proof in steps:
            update = calldata(feed, "submit", day, header, vote)
            request = calldata(reader, "atLatest", day, header, address, proof)
            result = hx(encode(["(bytes32,uint64,uint64,uint8)"], [proof[0]]))
            jobs.append(Job(day[0], update, request, result, hx(keccak(encode([native_daily.DAY], [day]))),
                            "walletTDH", proof[0][2]))
    else:
        start, rows = block_readings.inputs(metric, expected)
        wallet = block_readings.TYPES[metric] == block_readings.WALLET_READ
        types = ["uint32", "uint64", "uint64", "uint32", "uint64"] if wallet else ["bytes32", "int128", "uint64"]
        for block, frame, reading, value in rows:
            update = calldata(feed, "submit", frame)
            request = calldata(reader, "walletAtLatest" if wallet else "nicAtLatest", *reading)
            jobs.append(Job(block.epoch, update, request, hx(encode(types, value)), hx(block.root),
                            "walletTDH" if wallet else "nic", value[1]))
    check(len(jobs) == COUNT, "wrong job count")
    return feed, calldata(feed, "constructor", expected, start, creation), calldata(reader, "constructor", hx(FEED)), jobs


def pending(jobs, latest, initial):
    if latest == initial:
        return jobs[0]
    for i, job in enumerate(jobs):
        if latest == job.result:
            return jobs[i + 1] if i + 1 < len(jobs) else None
    raise ValueError("unrecognized accepted root")


def replay(metric, expected, standby=None):
    check(standby is None or 1 <= standby <= COUNT, "unexpected standby position")
    feed, create, view, jobs = build(metric, expected)
    daily = metric == "daily"
    bills = []
    with chain() as rpc:
        def call(to, body, error=None):
            selector = hx(keccak(error.encode())[:4]) if error else None
            return rpc("eth_call", {"to": hx(to), "data": body}, "latest", expected_error=selector)

        def latest():
            return call(FEED, calldata(feed, "latest"))

        bills.append(send(rpc, "feed", create, FEED))
        bills.append(send(rpc, "reader", view, APP))
        initial = latest()
        for i, job in enumerate(jobs, 1):
            alternate = i == standby
            if alternate:
                # Drop all local progress for the standby. Rebuild from the
                # signed fixture, pin and chain state only. Never sign again.
                before = perf_counter()
                _, rebuilt_create, rebuilt_view, rebuilt = build(metric, expected)
                candidate = pending(rebuilt, latest(), initial)
                check(rebuilt_create == create and rebuilt_view == view and candidate == job, "standby mismatch")
                job = candidate
                rebuild_ms = round((perf_counter() - before) * 1000, 3)
            call(APP, job.request, "WrongDay()" if daily else ("NoSample()" if i == 1 else "WrongBlock()"))
            bill = send(rpc, "accept", job.update, seat=int(alternate))
            check(latest() == job.result, "wrong accepted checkpoint")
            before = perf_counter()
            result = call(APP, job.request)
            read_ms = round((perf_counter() - before) * 1000, 3)
            check(result == job.expected, "unexpected reading")
            call(FEED, job.update, "WrongDay()" if daily else "BadSequence()")
            if i > 1:
                call(APP, jobs[i - 2].request, "WrongDay()" if daily else "WrongBlock()")
            bill.update({"day" if daily else "epoch": job.number, job.label: job.score,
                         "read_bytes": len(raw(job.request)), "read_ms": read_ms})
            if alternate:
                bill["rebuild_ms"] = rebuild_ms
            bills.append(bill)
        check(pending(jobs, latest(), initial) is None, "incomplete history")
    return dict(kind=metric, receipts=bills, total_gas=sum(b["gas"] for b in bills),
                update_gas=sum(b["gas"] for b in bills[2:]), update_bytes=sum(b["size"] for b in bills[2:]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metric", choices=[*block_readings.TYPES, "daily"])
    parser.add_argument("anchor", help="independently recorded 32-byte pin")
    parser.add_argument("--standby", type=int, help="one-based update to rebuild with another sender")
    options = parser.parse_args()
    print(json.dumps(replay(options.metric, raw(options.anchor), options.standby), indent=2))
