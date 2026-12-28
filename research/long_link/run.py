"""Drive canonical daily proofs, alternating fresh callers and simulating an interruption."""

import json
from time import perf_counter

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check
from tools.r19 import compact
from tools.r19 import native_relay as wire
from tools.r19 import recovery_cost as rc
from tools.r19.compact import hx
from tools.r19.compact_cost import SEE, Local, elapsed, send_update, tx_record
from tools.r19.sepolia import raw

from .archive import Sparse
from .build import PIN
from .meter import (
    CEILING,
    ZERO,
    attest,
    deliver,
    local,
    mutated,
    prior_controls,
    refuses,
)


def epochs(n):
    return [36 * i + 33 for i in range(n)] + [36 * n]


def run_one(source, dest, n):
    begin = perf_counter()
    name = dest.name
    b = Sparse(source)
    links = epochs(n)
    restart = max(1, n // 2)
    reference = compact.read(dest / "deployment.json")
    with local() as rpc:
        v = Local(b, rpc, 0, dest / "work/foundry-out", recovery=True)
        tag, initial = rc.origin(v)
        check(
            v.pin == raw(PIN) and tag == raw(reference["scope"]),
            "bootstrap or initial scope",
        )
        check(
            hx(keccak(raw(rpc("eth_getCode", SEE, "latest"))))
            == reference["contracts"]["meter"]["runtimeHash"],
            "changed verifier",
        )
        check(
            all(
                a["calldata"] == r["calldata"]
                for a, r in zip(reference["receipts"], v.receipts, strict=True)
            ),
            "unexpected deployment bytes",
        )
        published = int.from_bytes(v.call("publishedThrough"), "big")
        check(published == 20746 and initial[5] == 0, "not genesis")
        negatives = prior_controls(b, v, tag)
        staged = []
        duplicates = []
        for i, e in enumerate(links):
            staging = i < n
            t = perf_counter()
            data, height, row = rc.from_archive(b, v, e, staging)
            build = elapsed(t)
            check(len(raw(data)) <= 130000, "input budget")
            again = None
            if i == restart:
                t = perf_counter()
                b = Sparse(source)
                fresh = rc.from_archive(b, v, e, staging)
                check(fresh == (data, height, row), "different restarted evidence")
                again = elapsed(t)
                data, height, row = fresh
            seat = i % 2
            if not staging:
                check(
                    row["slot"] == 288 * n
                    and row["timeMs"] == initial[6] + n * 86400000,
                    "not exact requested day",
                )
                progress = rc.progress(v, row["day"])
                check(
                    all(v.call("authorized", d) == ZERO for d in staged),
                    "prepared day exposed",
                )
                evidence = raw(data)
                outer = decode(["bytes"], evidence[4:])[0]
                terminal = decode([compact.LINK + "[]"], outer[32:])[0][0]
                bad = mutated(terminal, 5, mutated(terminal[5], 8, terminal[5][7]))
                refuses(
                    v, "advance", (tag + b.encode([bad]),), "WrongBlock()", 1 - seat
                )
                check(
                    rc.origin(v) == (tag, initial)
                    and rc.progress(v, row["day"]) == progress,
                    "bad opening changed state",
                )
                negatives.append("terminal opening")
            t = perf_counter()
            before, tx, probe = deliver(v, data, seat, staging, tag, initial)
            sent = elapsed(t)
            result = tx_record(tx, "prepare" if staging else "advance", data)
            recorded = rc.verify_logs(b, tx, b.records[e], staging, tag)
            tip = v.latest()
            if staging:
                check(
                    not before and (tag, initial) == rc.origin(v),
                    "premature publication",
                )
                day = row["day"] + 1
                check(
                    day == 20747 + i
                    and rc.progress(v, day)
                    == (row["height"], raw(row["root"]), wire.state(row["state"])[12])
                    and v.call("authorized", day) == ZERO
                    and int.from_bytes(v.call("publishedThrough"), "big") == published,
                    "preparation changed authority",
                )
                staged.append(day)
            else:
                check(
                    decode([v.output], before)[0] == tip and rc.origin(v)[0] != tag,
                    "wrong preview or scope",
                )
                check(
                    tip[:10]
                    == (
                        raw(row["network"]),
                        raw(row["root"]),
                        raw(row["stateCommitment"]),
                        e,
                        row["slot"],
                        row["height"],
                        row["timeMs"],
                        row["rule"],
                        wire.state(row["state"])[-1],
                        wire.state(row["state"])[11],
                    ),
                    "wrong endpoint",
                )
                check(
                    int.from_bytes(v.call("publishedThrough"), "big") == row["day"]
                    and v.call("authorized", row["day"] + 1) == ZERO,
                    "improper publication range",
                )
                for day in staged:
                    check(
                        v.call("authorized", day) == raw(b.lists[day]["root"])
                        and rc.progress(v, day) == (0, ZERO, ZERO),
                        "publication mismatch",
                    )
            loss = rc.duplicate(v, data, seat, True)
            check(
                loss["calldata"] == result["calldata"] and v.latest() == tip,
                "different duplicate",
            )
            duplicates.append(loss)
            result.update(
                epoch=e,
                start=height,
                end=row["height"],
                accepted=tip[5],
                seat=seat,
                rule=row["rule"],
                buildMs=build,
                restartMs=again,
                sendMs=sent,
                root=row["root"],
                weight=recorded,
                duplicateRefused=True,
            )
            v.receipts.append(result)
        deliveries = v.receipts[2:]
        attest(rpc, v.receipts + duplicates + ([probe] if probe else []))
        report = {
            "limitProbe": probe,
            "terminalLimit": CEILING if probe else rc.RATE,
            "source": b.profile["name"],
            "version": name,
            "slotMs": b.slot_ms,
            "bootstrap": hx(v.pin),
            "scope": hx(tag),
            "initial": initial[5],
            "initialRoot": hx(initial[1]),
            "end": tip[5],
            "root": hx(tip[1]),
            "state": hx(tip[2]),
            "daysPrepared": staged,
            "publications": 1,
            "controls": negatives,
            "receipts": v.receipts,
            "losses": duplicates,
            "gas": sum(r["gas"] for r in deliveries),
            "bytes": sum(r["size"] for r in deliveries),
            "duplicateGas": sum(r["gas"] for r in duplicates),
            "totalGas": sum(r["gas"] for r in v.receipts),
            "totalSize": sum(r["size"] for r in v.receipts),
            "maxGas": max(r["gas"] for r in deliveries),
            "maxBytes": max(r["size"] for r in deliveries),
            "finalGas": deliveries[-1]["gas"],
            "elapsedMs": elapsed(begin),
        }
    (dest / f"run-{n}.json").write_text(json.dumps(report, indent=2))
    print(
        name,
        n,
        {
            k: report[k]
            for k in (
                "end",
                "root",
                "gas",
                "bytes",
                "finalGas",
                "maxGas",
                "maxBytes",
                "duplicateGas",
                "elapsedMs",
            )
        },
        flush=True,
    )
    return report


def drill(source, dst):
    b = Sparse(source)
    name = dst.name
    receipts = []
    with local() as rpc:
        v = Local(b, rpc, 0, dst / "work/foundry-out", recovery=True)
        old, a = rc.origin(v)
        check(
            hx(old) == compact.read(dst / "deployment.json")["scope"],
            "wrong starting point",
        )

        def deliver(e, staging, tag):
            data, height, row = rc.from_archive(b, v, e, staging)
            seat = len(receipts) % 2
            before, tx = send_update(rpc, data, seat)
            votes = rc.verify_logs(b, tx, b.records[e], staging, tag)
            now, point = rc.origin(v)
            if staging:
                check(
                    before == b""
                    and tag == now
                    and v.call("authorized", row["day"] + 1) == ZERO,
                    "premature publication",
                )
            else:
                check(
                    decode([v.output], before)[0] == point
                    and now != tag
                    and hx(point[1]) == row["root"],
                    "wrong publication",
                )
            receipts.append(
                {
                    **tx_record(tx, "prepare" if staging else "advance", data),
                    "scope": hx(tag),
                    "old": height,
                    "epoch": e,
                    "accepted": point[5],
                    "votes": votes,
                }
            )
            return now, point

        for e in epochs(30)[:-1]:
            check(deliver(e, True, old) == (old, a), "changed checkpoint")
        tip, _, _ = rc.from_archive(b, v, 1080, False)
        initial = raw(tip)
        stale = decode(["bytes"], initial[4:])[0]
        check(stale[:32] == old and rc.progress(v, 20776)[0] > 0, "missing preparation")
        fresh, b7 = deliver(252, False, old)
        check(b7[5] == 2016, "expected day seven")
        for d in range(20747, 20777):
            expect = raw(b.lists[d]["root"])
            check(v.call("installed", d) == expect, "lost installed row")
            check(
                v.call("authorized", d) == (expect if d <= 20753 else ZERO),
                "wrong scope authority",
            )
            check(rc.progress(v, d) == (0, ZERO, ZERO), "stale progress")
        refuses(v, "advance", (stale,), "BadSequence()")
        refuses(v, "advance", (fresh + stale[32:],), "BadSequence()")
        check((fresh, b7) == rc.origin(v), "stale submission changed state")
        # Build from the shorter publication using a different local reader.
        b = Sparse(source)
        for e in epochs(30)[7:-1]:
            check(deliver(e, True, fresh) == (fresh, b7), "intermediate update")
        endtag, final = deliver(1080, False, fresh)
        check(
            final[5] == 8640
            and hx(final[1]) == compact.read(dst / "run-30.json")["root"],
            "other endpoint",
        )
        for d in range(20746, 20777):
            check(
                v.call("authorized", d) == raw(b.lists[d]["root"]),
                "earlier generation lost",
            )
            check(rc.progress(v, d) == (0, ZERO, ZERO), "leftover progress")
        check(v.call("authorized", 20777) == ZERO, "excess authority")
        refuses(v, "advance", (stale,), "BadSequence()")
        check(rc.origin(v) == (endtag, final), "changed after stale retry")
        attest(rpc, v.receipts + receipts)
        report = {
            "deploy": v.receipts,
            "updates": receipts,
            "shortRoot": hx(b7[1]),
            "root": hx(final[1]),
            "controls": ["stale", "retagged", "staleAfterFinal"],
            "completed": 2,
            "daysPrepared": [30, 23],
            "gas": sum(r["gas"] for r in receipts),
            "size": sum(r["size"] for r in receipts),
        }
        (dst / "abandon.json").write_text(json.dumps(report, indent=2))
        print(name, report["gas"], report["size"], report["root"], flush=True)
    return report
