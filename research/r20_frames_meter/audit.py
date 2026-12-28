"""Audit the V34 trial, including the exact changed field in each refusal."""

import json
import sys
from collections import Counter
from unittest.mock import patch

from research.r20_catchup_meter.review import prague_total
from research.r20_large_meter.compare import group
from research.r20_large_meter.meter import BLOCK, check, m, priority, validate
from research.r20_modules_meter.audit import witness
from research.r20_modules_meter.comparison import ancestry
from research.r20_progress_meter.evidence import arguments
from research.r20_progress_meter.meter import replacement

from .evidence import history, storage
from .meter import CASE, OUT, checked, driver, inputs, keys, packet, reserve

RACE = (
    "prepare",
    "wrongState",
    "shortProof",
    "publishFix",
    "duplicateFix",
    "staleCatchUp",
    "duplicatePrepare",
    "memo",
    "weights",
    "shortDigest",
    "digest",
    "selected",
    "parent",
    "opening",
    "signedFrame",
    "missingFrame",
    "extraFrame",
    "reverse",
    "fullInstead",
    "advance",
    "duplicateAdvance",
)


def controls(frames, checks):
    by_id = {r["number"]: (r, d) for r, d in frames}

    def raw(n):
        return by_id[n][1]

    def changed(data):
        return bytes([data[0] ^ 1]) + data[1:]

    def replace(seq, i, item):
        return (*seq[:i], item, *seq[i + 1 :])

    check([by_id[n][0]["seat"] for n in (118, 121, 137)] == [1, 0, 2], "callers")
    fix, proof = arguments("publishFix", raw(121))
    other, same = arguments("publishFix", raw(119))
    check(
        other[2] == fix[2] - 1
        and proof == same
        and arguments("publishFix", raw(120)) == (fix, proof[:-1]),
        "publication controls",
    )
    check(
        raw(121) == raw(122) and raw(118) == raw(124) and raw(137) == raw(138),
        "duplicate inputs",
    )
    (full,), _, _, _, _ = packet(*by_id[118])
    (rest,), weights, memo, lo, hi = packet(*by_id[137])
    stale, path = arguments("catchUp", raw(123))
    check(arguments("advance", raw(137)) == (stale,), "different continuation")
    ancestry(path, 264, m.raw(checks[0]["root"]), full[0][1])
    a, p, digest, _, _, openings, suffix = rest
    variants = [
        (rest, weights, memo[:-1]),
        (rest, weights[:-1] + changed(weights[-1:]), memo),
        (replace(rest, 2, digest[:-1]), weights, memo),
        (replace(rest, 2, changed(digest)), weights, memo),
        (replace(rest, 0, (changed(a[0]), a[1])), weights, memo),
        (replace(rest, 1, (changed(p[0]), p[1])), weights, memo),
        (replace(rest, 5, (changed(openings[0]),)), weights, memo),
        (
            replace(
                rest,
                6,
                replace(suffix, 0, replace(suffix[0], 0, changed(suffix[0][0]))),
            ),
            weights,
            memo,
        ),
        (replace(rest, 6, suffix[:-1]), weights, memo),
        (replace(rest, 6, (*suffix, suffix[-1])), weights, memo),
        (replace(rest, 6, suffix[::-1]), weights, memo),
        (full, weights, memo),
    ]
    for n, (link, w, prior) in enumerate(variants, 125):
        check(
            packet(*by_id[n]) == ((link,), w, prior, lo, hi),
            "unexpected control " + str(n),
        )
    for n in range(118, 139):
        expected = {
            118: None,
            119: "WrongState()",
            120: "BadWitness()",
            121: None,
            124: "AlreadyInstalled()",
            126: "WrongRoster()",
            137: None,
        }.get(n, "BadSequence()")
        check(by_id[n][0]["refused"] == expected, "race outcome")
    return {
        "envelopeBytes": len(stale),
        "envelopeKeccak": m.hx(m.keccak(stale)),
        "ancestryBytes": len(path),
    }


def audit(pin, filename):
    priority()
    case, doc, frames, gaps, initial = inputs()
    saved = json.loads(checked(OUT / "race", "result.json", pin))
    check(
        saved["program"] == m.REV
        and saved["chain"] == 31337
        and saved["blockLimit"] == BLOCK
        and saved["empty"] == gaps
        and saved["source"] == case.source
        and saved["build"] == case.compiled,
        "provenance",
    )
    accepted = []
    refused = []
    pairs = {}
    for (r, _), b, raw in zip(frames, saved["calls"], saved["witnesses"], strict=True):
        validate(r, b)
        witness(r, raw, b)
        pairs[r["number"]] = (r, b)
        (accepted if r["accepted"] else refused).append((r, b))
    for n, alt in zip([121, 137], saved["standby"], strict=True):
        check(n == alt["number"], "preview")
        r, b = pairs[n]
        replacement(r, alt["bill"], b)
    check(
        Counter(r["refused"] for r, b in refused)
        == {
            "AlreadyInstalled()": 3,
            "MissingPage()": 2,
            "WrongRoster()": 2,
            "MissingAuthority()": 1,
            "InvalidWeights()": 2,
            "WrongState()": 1,
            "BadWitness()": 1,
            "BadSequence()": 14,
        },
        "refusals",
    )
    checks = history(doc, frames, saved["calls"], initial)
    race = controls(frames, checks)
    check(
        saved["slots"] == {k: m.hx(v) for k, v in keys(case, doc, frames).items()},
        "slot derivation",
    )
    storage(saved, doc, checks)
    parts = {
        "initial": accepted[:24],
        "handovers": accepted[24:-3],
        "final": accepted[-3:],
        "success": accepted,
        "refusals": refused,
    }
    check(
        all(
            prague_total([r for r, b in part]) == doc["costs"][k]
            for k, part in parts.items()
        ),
        "Prague totals",
    )
    for j, t in enumerate(doc["transitions"]):
        i = 24 + 3 * j
        check(
            t["link"] == prague_total([r for r, b in accepted[i : i + 2]])
            and t["other"] == prague_total([accepted[i + 2][0]]),
            "handover totals",
        )
    check(all(pairs[c["prepare"]][1]["newSlots"] == 1 for c in checks), "memo storage")
    result = {
        "program": m.REV,
        "build": CASE.compiled,
        "summary": CASE.summary,
        "source": CASE.source,
        "artifact": CASE.artifact,
        "result": pin,
        "checks": checks,
        "publications": doc["publications"],
        "race": race,
        "costs": {k: group(items) for k, items in parts.items()},
        "afterSetup": group(accepted[24:]),
        "deployment": group(accepted[:14]),
        "methods": {
            k: group([(r, b) for r, b in accepted if r["action"].endswith("." + k)])
            for k in sorted({r["action"].split(".")[-1] for r, b in accepted})
        },
        "raceCosts": {k: group([pairs[n]]) for n, k in enumerate(RACE, 118)},
        "preparations": group([pairs[c["prepare"]] for c in checks]),
        "continuations": group([pairs[c["finish"]] for c in checks]),
    }
    path = OUT / "race" / filename
    check(path.resolve().parent == OUT / "race", "output")
    with patch.multiple(driver, reserve=reserve, OUT=OUT):
        print(path, driver.dump(path, result))
    print(result["costs"], result["afterSetup"], result["deployment"], checks[-1])


if __name__ == "__main__":
    audit(*sys.argv[1:])
