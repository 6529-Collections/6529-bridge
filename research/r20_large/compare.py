"""Compare exact signed endpoints, transport costs and observed results."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_abi import decode
from eth_hash.auto import keccak

from reader.codec import check, parse
from research.r20.day_one import totals
from research.r20_compact.replay import evidence
from research.r20_wide.compare import signature
from tools.r19.compact import LINK
from tools.r19.daily_cost import hx

from .build import HERE, NAME
from .transport import envelope


def costs(receipts):
    paid = [x for x in receipts if x["accepted"]]

    def fee(rows):
        return {
            **totals(rows),
            "peak": max(row["gas"] for row in rows),
            "largest": max(row["size"] for row in rows),
        }

    out = {
        "success": fee(paid),
        "refused": fee([x for x in receipts if not x["accepted"]]),
    }
    for method in (
        "constructor",
        "stage",
        "register",
        "install",
        "reuse",
        "prepare",
        "advance",
    ):
        matching = [r for r in paid if r["action"].endswith("." + method)]
        if matching:
            out[method] = fee(matching)
    check(
        (out["constructor"]["count"], out["advance"]["count"]) == (14, 23), "call count"
    )
    return out


def read(path, digest):
    b = path.read_bytes()
    check(sha256(b).hexdigest() == digest, "changed " + path.name)
    return b


def audit(case, meta, stops, n, prediction, build):
    doc = parse(read(case / "run.json", meta["receipts"]))
    check(
        doc["stops"] == stops and doc["version"] == 29 and doc["profile"] == case.name,
        "route",
    )
    check(
        doc["runtime"] == {k: "0x" + s["runtime"] for k, s in build["sizes"].items()},
        "runtime",
    )
    check(
        len(doc["eligibility"]) == len(doc["history"]) == 23
        and doc["history"] == prediction["history"],
        "different claim",
    )
    windows = signature(doc, n)
    check(
        (windows["history"], windows["digest"], windows["tally"])
        == (prediction["historyHash"], prediction["linkHash"], prediction["tallyHash"]),
        "different prediction",
    )
    commands = []
    cursor = 0
    actor = 0
    weights = b""
    signatures = 0
    payloads = []
    successes = []
    for r in doc["receipts"]:
        check(r["dataFile"] == str(r["number"]) + ".bin", "number")
        b = read(case / r["dataFile"], r["sha256"])
        check(
            len(b) == r["size"] <= 125000
            and 0 < r["gas"] <= 16_000_000
            and hx(keccak(b)) == r["calldata"],
            "resources",
        )
        check(r["accepted"] == (r["refused"] is None), "outcome")
        if not r["accepted"]:
            check(
                r["returnHash"] == hx(keccak(keccak(r["refused"].encode())[:4])),
                "refusal hash",
            )
            continue
        successes.append(r["gas"])
        if r["action"] not in (NAME + ".prepare", NAME + ".advance"):
            commands.append(
                (r["action"], r["seat"], r["calldata"], r["returnHash"], r["logsHash"])
            )
            continue
        check(r["preview"] == 3 - r["seat"] and r["seat"] in (1, 2), "preview")
        method = r["action"].split(".")[1]
        check(b[:4] == keccak((method + "(bytes)").encode())[:4], "selector")
        payload = decode(["bytes"], b[4:])[0]
        links, rows, memo, first, stop = decode(
            [LINK + "[]", "bytes", "bytes", "uint8", "uint8"], payload
        )
        check(
            len(links) == 1 and payload == envelope(links[0], rows, memo, first, stop),
            "transport",
        )
        check(
            stop == stops[cursor] and first == (stops[cursor - 1] if cursor else 0),
            "frame order",
        )
        digest = hx(keccak(evidence(links[0])))
        check(doc["history"][signatures]["digest"] == digest, "wrong link")
        check(len(rows) == n * 9 and bool(memo) == bool(cursor), "weight or state size")
        if cursor:
            check(actor != r["seat"] and weights == rows, "sender or weight")
        weights = rows
        actor = r["seat"]
        cursor += 1
        if method == "prepare":
            check(stop < 8 and r["returnHash"] == hx(keccak(b"")), "early publication")
        else:
            check(stop == 8 and cursor == len(stops), "incomplete sequence")
            commands.append(
                (r["action"], actor, digest, r["returnHash"], r["logsHash"])
            )
            payloads.append(digest)
            signatures += 1
            cursor = 0
    check(signatures == 23 and not cursor, "delivery")
    summary = costs(doc["receipts"])
    check(
        sum(successes) == summary["success"]["gas"] == meta["accepted"]["gas"]
        and max(successes) == meta["peak"],
        "billing",
    )
    return commands, payloads, doc["eligibility"], summary


def compare(split, oracle, oracle_digest, direct=None):
    expected = parse(read(oracle, oracle_digest))
    sources = [split] if direct is None else [split, direct]
    result = {}
    remembered = {}
    cases = None
    for source in sources:
        meta = parse((source / "summary.json").read_bytes())
        n = meta["build"]["seats"]
        encoded = (json.dumps(meta["build"], indent=2) + "\n").encode()
        check(
            sha256(encoded).hexdigest()
            == parse((HERE / "compiled.json").read_bytes())[str(n)],
            "code pin",
        )
        check((source != split) == (meta["stops"] == [8]), "schedule")
        if cases is None:
            cases = set(meta["cases"])
        check(set(meta["cases"]) == cases, "different route sets")
        for name, info in meta["cases"].items():
            offset = int(name.split("-")[1])
            pred = next(
                p
                for p in expected["predictedV29"]
                if p["posts"] == [5760 + offset, 6048 + offset]
            )
            calls, payloads, windows, fees = audit(
                source / name, info, meta["stops"], n, pred, meta["build"]
            )
            check(remembered.setdefault(name, calls) == calls, "different publication")
            check(
                remembered.setdefault(offset, (payloads, windows))
                == (payloads, windows),
                "different eligibility or evidence",
            )
            result.setdefault(name, {})[",".join(str(i) for i in meta["stops"])] = fees
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("split", type=Path)
    cli.add_argument("oracle", type=Path)
    cli.add_argument("digest")
    cli.add_argument("--direct", type=Path)
    args = cli.parse_args()
    print(
        json.dumps(
            compare(args.split, args.oracle, args.digest, args.direct),
            indent=2,
            sort_keys=True,
        )
    )
