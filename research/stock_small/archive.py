"""Replay an already pinned stock_recovery archive without scanning the native index."""

import argparse
import json
from functools import partial
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from eth_abi import decode, encode
from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import ROOT
from research.long_link.evidence import receipts
from research.long_link.meter import local, mutated
from research.stock_recovery import run as baseline
from research.stock_windows.select import FIRST, ZERO
from tools.r19.compact import hx
from tools.r19.compact_cost import elapsed, send_update, tx_record
from tools.r19.sepolia import raw

from .build import budget
from .compare import parity, payload, verify_pins
from .run import FEED, WORK, Feed, checked, meter, original_args


class Archive:
    def __init__(self, path, digest, profile, days):
        self.directory = path.parent
        self.report = r = json.loads(checked(path, digest))
        self.route = r["route"]
        self.plan = self.route["handover"] + [r["terminal"]]
        self.txs = r["transactions"]
        check(
            1 <= days <= 366
            and r["days"] == days
            and len(self.plan) == days + 1
            and len(self.txs) == 2 + 2 * len(self.plan)
            and r["receipts"] == receipts(self.txs)
            and r["contracts"]["feed"]["runtimeHash"] == meter.CLOCKS[profile].runtime
            and r["bootstrap"] == hx(meter.CLOCKS[profile].pin),
            "original archive identity",
        )
        data = payload(self.directory, self.txs[1])
        check(
            keccak(data[:-1856]).hex() == meter.CLOCKS[profile].init
            and data[-1856:-1792] == (64).to_bytes(32, "big") + FEED.rjust(32, b"\0")
            and data[-1792:] == original_args(profile),
            "original genesis bytes",
        )
        (self.start,) = decode(
            [meter.wire.START], (32).to_bytes(32, "big") + data[-1792:]
        )

    def link(self, selection, origin):
        i = selection["day"] - FIRST
        check(
            0 <= i < len(self.plan)
            and self.plan[i] == selection
            and origin == baseline.prior(self.route, i, self.start),
            "different predecessor",
        )
        tx = self.txs[2 + 2 * i]
        action = "prepare" if i < len(self.plan) - 1 else "advance"
        data = payload(self.directory, tx)
        check(
            tx["action"] == action
            and data[:4] == keccak((action + "(bytes)").encode())[:4]
            and tx["status"] == 1
            and len(data) <= 130000,
            "update form",
        )
        (packed,) = decode(["bytes"], data[4:])
        (link,) = decode([meter.LINK], packed)
        return link

    @staticmethod
    def row(link, selection):
        fields, state = link[0]
        raw_state = encode(
            ["bytes32", meter.wire.STATE], [keccak(b"6529.State.v2"), state]
        )
        digest = keccak(raw_state)
        root = keccak(
            encode(
                ["bytes32", "uint16", "bytes32", "bytes32"],
                [keccak(b"6529.BlockRoot.v1"), 1, digest, fields],
            )
        )
        check(
            selection["root"] == hx(root)
            and selection["epoch"] == state[4]
            and selection["height"] == state[2]
            and selection["roster"] == hx(state[11]),
            "selected checkpoint preimage",
        )
        return {
            "network": hx(state[0]),
            "rule": state[1],
            "height": state[2],
            "timeMs": state[3],
            "epoch": state[4],
            "slot": selection["slot"],
            "state": hx(raw_state),
            "stateCommitment": hx(digest),
            "root": hx(root),
        }


def verify_terminal_controls(v, day, link):
    snap = v.snapshot(day)
    v.refuse(v.data(mutated(link, 7, b""), False), "BadOpening()", 0)
    changed = link[7][:-1] + bytes([link[7][-1] ^ 1])
    v.refuse(v.data(mutated(link, 7, changed), False), "WrongHistory()", 0)
    check(snap == v.snapshot(day), "authority changed in negative control")
    return ["no prior authority path", "wrong prior authority path"]


def replay(work, path, digest, profile, days):
    started = perf_counter()
    work = work.resolve()
    check(
        not work.exists()
        and not work.is_relative_to(ROOT)
        and not work.is_relative_to(path.parent.resolve()),
        "fresh output separate from sealed archive",
    )
    budget(work.parent)
    b = Archive(path, digest, profile, days)
    (work / "transactions").mkdir(parents=True)
    scan = elapsed(started)
    switch = max(1, (days + 1) // 2)
    success, failures = [], []
    with local() as rpc:
        v = Feed(b, rpc, WORK / profile.upper(), profile)
        initial = v.latest()
        deploy = [meter.save(rpc, work, tx) for tx in v.receipts]
        verify_pins(v.contracts, profile, hx(v.pin))
        tests = baseline.controls(v, b, b.route, b.plan[-1])
        for i, selection in enumerate(b.plan):
            stage = i < days
            day = FIRST + i
            t = perf_counter()
            origin = v.origin(day)
            check(
                selection["day"] == day
                and v.origin(day + 1) == meter.NONE
                and v.call("authorized", day) == raw(selection["roster"])
                and v.call("authorized", day + 1) == ZERO,
                "day order",
            )
            link = b.link(selection, origin)
            data = v.data(link, stage)
            build = elapsed(t)
            seat = int(i >= switch)
            if i == switch:
                t = perf_counter()
                b = Archive(path, digest, profile, days)
                check(
                    v.data(b.link(selection, origin), stage) == data, "takeover bytes"
                )
                restart = {
                    "after": i,
                    "nextEpoch": selection["epoch"],
                    "ms": elapsed(t),
                }
            if not stage:
                tests.extend(verify_terminal_controls(v, day, link))
            old, repeated = b.txs[2 + 2 * i : 4 + 2 * i]
            check(
                raw(data)
                == payload(b.directory, old)
                == payload(b.directory, repeated),
                "replay payload",
            )
            row = b.row(link, selection)
            t = perf_counter()
            preview, receipt = send_update(rpc, data, seat)
            submit = elapsed(t)
            item = tx_record(receipt, "prepare" if stage else "advance", data)
            meter.confirm(v, row, selection, receipt, preview, item, stage, initial)
            entries = link[3]
            item.update(
                epoch=selection["epoch"],
                height=selection["height"],
                day=day,
                seat=seat,
                originHeight=origin[1],
                originRoot=hx(origin[0]),
                counts=[
                    selection["weight"],
                    sum(e[-1] for e in entries),
                    sum(e[-1] for e in entries if e[1]),
                    sum(e[-1] for e in entries if e[2]),
                ],
                paths=[len(p) for p in (*link[2], link[7])],
                buildMs=build,
                submitMs=submit,
            )
            success.append(meter.save(rpc, work, item))
            parity(old, item)
            failure = baseline.failed(
                v, work, data, day, 1 - seat, "BadLink()", "duplicate"
            )
            parity(repeated, failure)
            failures.append(failure)
        for j, selection in enumerate(b.plan):
            check(
                v.origin(FIRST + j) == baseline.prior(b.route, j, b.start)
                and v.call("authorized", FIRST + j) == raw(selection["roster"]),
                "retained authority",
            )
        txs = sorted(deploy + success + failures, key=lambda x: x["number"])
        check(
            int(rpc("eth_blockNumber"), 16) == len(txs)
            and tests == b.report["controls"],
            "replay coverage",
        )
    report = {
        k: b.report[k]
        for k in (
            "slot",
            "tipSha256",
            "indexSha256",
            "inputs",
            "historySha256",
            "days",
            "route",
            "terminal",
        )
    }
    report.update(
        bootstrap=hx(v.pin),
        transactions=txs,
        takeover=restart,
        contracts=v.contracts,
        setup=baseline.charge(deploy),
        success=baseline.charge(success),
        duplicates=baseline.charge(failures),
        controls=tests,
        receipts=receipts(txs),
        scanMs=scan,
        selectionMs=0,
        wallMs=elapsed(started),
        archiveSha256=digest,
        replaySource="original ABI transactions, no native archive rescan",
    )
    with patch.object(baseline, "Feed", partial(Feed, profile=profile)):
        report["missingAuthority"] = baseline.missing_authority(
            work / "negative", b, b.route, b.plan[-1], WORK / profile.upper()
        )
    baseline.record(work, report)
    print("run.json", sha256((work / "run.json").read_bytes()).hexdigest(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--profile", choices=("y", "z"), required=True)
    parser.add_argument("--days", type=int, required=True)
    a = parser.parse_args()
    replay(a.work, a.reference, a.sha256, a.profile, a.days)
