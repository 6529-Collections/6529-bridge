"""Check publication scope and changes to the signed links against the native archive."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20.day_one import totals
from research.r20.model import commitment
from research.r20_compact.replay import evidence
from research.r20_compact.source import history, make_link
from research.r20_large import transport
from research.r20_large_input import source
from research.r20_large_meter.evidence import ENVELOPE, point, read
from research.r20_native.replay import describe
from research.r20_resume.archive import payload
from tools.r19.shs_cost import STATE, hx

from .build import NAME, VERSIONS, verify
from .progress import marker

SLOTS = (*(264 + 288 * i for i in range(21)), 6064)
PUBLIC = {
    "full": [6064],
    "reuse": [6064],
    "seed": [264, 6064],
    "release": [5736, 6064],
    "race": [264, 6024, 6064],
}


def checked(path, expected):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == expected, "pin mismatch " + path.name)
    return parse(data)


def expectations(a, reference, version=30):
    if version >= 33:
        from research.r20_early_input.source import shorten

        check(
            reference["version"] == 33
            and tuple(r["slot"] for r in reference["history"]) == SLOTS,
            "wrong early selections",
        )
        result = {}
        prior = 0
        for r in reference["history"]:
            slot = r["slot"]
            link, offset, stake = shorten(
                make_link(
                    source.CLOCK, a.rows, a.frames, a.paths, prior, slot, installed=True
                ),
                a,
            )
            root, sr = point(link[0])
            state = link[0][1]
            t = describe(link[-1][0])[1]
            end = describe(link[-1][-1])[1]
            chosen = (
                state[0],
                root,
                sr,
                state[4],
                slot,
                state[2],
                state[3],
                state[1],
                state[-1],
                state[11],
                t,
            )
            data = evidence(link)
            day = source.FIRST + slot // 288
            check(
                hx(keccak(data)) == r["digest"]
                and [hx(root), hx(t), hx(end), hx(state[11])]
                == [r[k] for k in ("root", "t", "last", "roster")]
                and r["tally"][0] == stake
                and hx(commitment(marker((*chosen, 33), 16 + offset))) == r["observed"],
                "different early support",
            )
            # Verify the pinned V33 observation above before computing this
            # controller's distinct versioned commitment.
            observed = hx(commitment(marker((*chosen, version), 16 + offset)))
            result[slot] = (
                {**r, "observed": observed},
                data,
                chosen,
                transport.roster.weights(a.rows[day]),
            )
            prior = slot
        return result
    (route,) = [
        r for r in reference["predictedV29"] if r["history"][-1]["slot"] == 6064
    ]
    rows = {r["slot"]: r for r in route["history"]}
    check(len(rows) == 23 and set(rows) == {5776, *SLOTS}, "different V29 selections")
    prior = 0
    result = {}
    for slot in SLOTS:
        r = rows[slot]
        link = make_link(
            source.CLOCK, a.rows, a.frames, a.paths, prior, slot, installed=True
        )
        root, sr = point(link[0])
        state = link[0][1]
        target = describe(link[-1][0])[1]
        tip = describe(link[-1][-1])[1]
        raw = evidence(link)
        # At 6024 the predecessor changed from 5776 to 5736. Rebuild the old bytes too.
        old = (
            raw
            if slot != 6024
            else evidence((*link[:2], history(a.frames, 5776, slot), *link[3:]))
        )
        chosen = (
            state[0],
            root,
            sr,
            state[4],
            slot,
            state[2],
            state[3],
            state[1],
            state[-1],
            state[11],
            target,
        )
        day = source.FIRST + slot // 288
        credits = source.eligibility(link, a.rows)["stake"]
        check(
            hx(keccak(old)) == r["digest"]
            and (old == raw) == (slot != 6024)
            and [hx(root), hx(target), hx(tip), hx(state[11])]
            == [r[k] for k in ("root", "t", "last", "roster")]
            and a.final[slot // 8] == (slot + 16, hx(root))
            and r["tally"][0] == credits
            and hx(commitment(marker((*chosen, 29)))) == r["observed"],
            "different native ledger entry",
        )
        result[slot] = (r, raw, chosen, transport.roster.weights(a.rows[day]))
        prior = slot
    return result


def selected_calls(rows, folder):
    for row in rows:
        data = payload(folder, row)
        check(row["gas"] <= 16_000_000 and row["size"] <= 125_000, "budget exceeded")
        if row["accepted"] and row["action"].startswith(NAME + "."):
            method = row["action"].split(".")[-1]
            if method in ("prepare", "handover", "catchUp", "advance"):
                types = ["bytes", "bytes"] if method == "catchUp" else ["bytes"]
                check(
                    keccak((method + "(" + ",".join(types) + ")").encode())[:4]
                    == data[:4],
                    "selector",
                )
                args = read(types, data[4:])
                (link,), weights, memo, start, stop = read(ENVELOPE, args[0])
                yield (
                    link[0][1][2],
                    link,
                    weights,
                    memo,
                    start,
                    stop,
                    args[1:],
                    method,
                    row,
                )


def qualify(a, expected, folder, result, version, mode):
    rows = result["receipts"]
    paid = [r for r in rows if r["accepted"]]
    costs = result["costs"]
    check(
        totals(paid) == costs["success"]
        and totals([r for r in rows if not r["accepted"]]) == costs["refusals"]
        and costs["peakGas"] == max(r["gas"] for r in paid)
        and costs["peakBytes"] == max(r["size"] for r in paid),
        "billing",
    )
    check(
        result["version"] == version
        and result["profile"] == mode
        and [p["to"] for p in result["publications"]] == PUBLIC[mode],
        "visibility",
    )
    anchor = 0
    direct = None
    for entry in result["publications"]:
        slot = entry["to"]
        r, _, s, _ = expected[slot]
        check(
            entry["from"] == anchor
            and entry["root"] == r["root"]
            and entry["commitment"]
            == (
                r["observed"]
                if version >= 33
                else hx(commitment(marker((*s, version))))
            ),
            "public commitment",
        )
        if slot == 6064 and mode != "race":
            direct = history(a.frames, anchor, slot)
        anchor = slot
    summaries = {r["slot"]: r for r in result["frontiers"]}
    check(
        tuple(summaries) == SLOTS and len(result["frontiers"]) == 22,
        "wrong number of entries",
    )
    done = []
    next_start = 0
    for slot, link, weights, memo, start, stop, extra, method, row in selected_calls(
        rows, folder
    ):
        r, raw, s, w = expected[slot]
        item = summaries[slot]
        if version >= 34 and start:
            from research.r20_frames.wire import require_match

            ((original,),) = read(ENVELOPE[:1], raw)
            link = require_match(link, original, start)
        check(
            evidence(link) == raw
            and weights == w
            and slot == SLOTS[len(done)]
            and item["tally"] == r["tally"]
            and item["root"] == r["root"]
            and item["target"] == r["t"]
            and item["support"] == r["last"],
            "evidence drift",
        )
        check(
            start == next_start and stop > start and bool(start) == bool(memo),
            "discontinuous work",
        )
        next_start = stop
        if method == "prepare":
            check(stop < len(link[-1]), "early completion")
            # Restart from zero only when the earlier fix wins during preparation.
            if (
                mode == "race"
                and version < 32
                and slot == 6064
                and stop == result["stops"][-2]
                and row["number"]
                < next(p["number"] for p in paid if p["action"] == NAME + ".publishFix")
            ):
                next_start = 0
            continue
        check(stop == len(link[-1]), "short window")
        done.append(slot)
        next_start = 0
        if method == "catchUp":
            check(
                slot == 6064
                and extra == (direct,)
                and item["proof"] == hx(keccak(direct)),
                "wrong direct path",
            )
        else:
            check(not extra, "unused path")
        if method == "handover":
            check(
                row["returnHash"] == hx(keccak(b"")) and slot != 6064,
                "invalid staged return",
            )
        else:
            check(
                row["returnHash"] == hx(keccak(encode([STATE], [(*s, version)])))
                and slot in PUBLIC[mode],
                "wrong terminal",
            )
    check(tuple(done) == SLOTS and len(rows) > len(paid), "incomplete replay")
    return [(r["calldata"], r["seat"], r["refused"], r["accepted"]) for r in rows[14:]]


def compare(folder, reference, pin, build, version, groups, seats):
    oracle = checked(reference, pin)
    loaded = source.load(folder)
    expected = expectations(loaded, oracle, version)
    spec = verify(build, seats, version)
    check(loaded.pin.hex() == spec["bootstrap"], "bootstrap")
    report = {}
    for group in groups:
        folder, digest = group.split("=")
        directory = Path(folder)
        index = checked(directory / "summary.json", digest)
        check(index["build"] == spec, "build")
        for label, item in index["cases"].items():
            trial = directory / label
            report_data = checked(trial / "run.json", item["receipts"])
            check(
                all(
                    report_data["runtime"][k] == "0x" + v["runtime"]
                    for k, v in spec["sizes"].items()
                ),
                "deployment mismatch",
            )
            calls = qualify(loaded, expected, trial, report_data, version, label)
            key = label + "-" + "-".join(map(str, index["stops"]))
            check(key not in report, "case already checked")
            report[key] = {
                "profile": item["receipts"],
                "receipts": len(calls) + 14,
                "publication": PUBLIC[label],
                "postDeploy": sha256(json.dumps(calls).encode()).hexdigest(),
                "costs": report_data["costs"],
            }
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("oracle", type=Path)
    cli.add_argument("digest")
    cli.add_argument("build", type=Path)
    cli.add_argument("version", type=int, choices=VERSIONS)
    cli.add_argument("seats", type=int, choices=(256, 1024))
    cli.add_argument("cases", nargs="+", help="run folder=SHA256 of summary.json")
    args = cli.parse_args()
    answer = compare(
        args.archive,
        args.oracle,
        args.digest,
        args.build,
        args.version,
        args.cases,
        args.seats,
    )
    print(json.dumps(answer, sort_keys=True))
