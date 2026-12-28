"""Closed V35 deployment and Prague journal inputs."""

import json
from pathlib import Path

from eth_abi import encode
from eth_hash.auto import keccak

from research.r20_large_meter.evidence import SCHEMA, hx, read
from research.r20_large_meter.meter import LIMIT, NAMES, ROOT, USERS, check, m
from research.r20_progress_meter.source import CLOCK, SLOTS, Case

OUT = m.BASE / "meter35"
BUILDS = {
    256: (
        "direct30/s35",
        "74548608dedf9e67942ac8ac0f85861e36d941194150acc8e19fc67924f5be05",
        "047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83",
        "e61e343849a70a0b465e118a89dcebae9d1adcde0d10470911376d8829f5294f",
    ),
    1024: (
        "direct30/s35big",
        "37f2b0b5e0c9191456b85f1932466930af4a781b373f28a87b0fbd88e2a81b25",
        "c6dd73af363bdee03a767c632b7cea9907741b3db889800855c0ae27c9a1c20e",
        "2b7c2b222bcc20fb269776939deab050526fa194e36fdb034cdb4de9109ace7d",
    ),
}
CASES = {
    "direct256": (256, "direct", [8],
        "2bafa277e73ed8bcedaab5b2ab032c21cfba688c32b9a01ea65e93ee8f21be12"),
    "split256": (256, "split", [4, 8],
        "d30ad7c9010215758b5d6c8fa498ab314428147b50377eb312c226cdf1cd9350"),
    "race256": (256, "race", [4, 8],
        "6715e228b07da0a9cc2d3de6ab8d56d3381e53ccfff47e1c30d564ee69a7089a"),
    "four256": (256, "four", [1, 3, 5, 8],
        "c09c2b4615ca8e88debe2e54c382d383f24ad4a5325727c7df143902d06b4480"),
    "split1024": (1024, "split", [4, 8],
        "08e97d766e18ffdfea2e3315def1bae4b961eab95d1f67693f14cde6ed291418"),
    "race1024": (1024, "race", [4, 8],
        "7dbba0c75f07a0f3963e67290aac65c82774df76a98b89b8da4200e0e39603f8"),
    "four1024": (1024, "four", [2, 4, 6, 8],
        "edca821509a0bba8fc60f90cf9301a03f9b1af1337dbae4193a00bb6caf7820e"),
    "steps1024": (1024, "smallsteps", [1, 2, 3, 4, 5, 6, 8],
        "f91da47bbc811ef662b8fb210f735c0885cbfe46823e7b0b0187bf068e3fe24a"),
}


def checked(root, name, pin):
    path = root / name
    check(path == path.resolve() and path.parent == root, "source path")
    return m.read(path, pin)


def inputs(label):
    seats, route, stops, summary_pin = CASES[label]
    build, compiled, boot, artifact = BUILDS[seats]
    base = ROOT / "direct30" if seats == 256 else m.BASE / "r20-turn1024"
    race = route == "race"
    profile = "race" if race else "reuse"
    folder = base / (route + "35") / profile
    summary = json.loads(checked(folder.parent, "summary.json", summary_pin))
    pin = summary["cases"][profile]["receipts"]
    case = Case(seats, route, pin, build, compiled, boot, artifact, summary_pin)
    spec = json.loads(checked(ROOT / build, "build.json", compiled))
    doc = json.loads(checked(folder, "run.json", pin))
    fixed = Path(__file__).resolve().parents[1] / "r20_catchup/pick.json"
    check(
        json.loads(fixed.read_bytes())[str(seats)] == compiled
        and spec == summary["build"]
        and spec["version"] == doc["version"] == 35 and spec["seats"] == seats
        and spec["bootstrap"] == boot and doc["profile"] == profile
        and doc["stops"] == summary["stops"] == stops
        and summary["cases"][profile] == dict(
            receipts=pin, publications=doc["publications"], **doc["costs"]
        ), "source summary",
    )
    check(
        doc["runtime"] == {k: "0x" + spec["sizes"][k]["runtime"] for k in NAMES}
        and keccak(b"".join(m.raw(doc["runtime"][k]) for k in NAMES[:-1])).hex()
        == spec["modules"], "module binding",
    )
    rows = doc["receipts"]
    count = 16 + seats // 32 + 21 + 22 * len(stops) + int(race)
    check(
        len(rows) == count + (26 if race else 13)
        and sum(r["accepted"] for r in rows) == count
        and [x["slot"] for x in doc["frontiers"]] == list(SLOTS)
        and [x["to"] for x in doc["publications"]] ==
        ([264, 6024, 6064] if race else [6064]), "route",
    )
    nonce, clock = [0] * len(USERS), CLOCK
    frames, gaps = [], []
    for i, r in enumerate(rows):
        a = r["seat"]
        new = i < len(NAMES)
        fn = r["action"].split(".")[-1]
        publish = fn == "publishFix" and r["accepted"]
        check(
            a in range(3) and USERS[a] == r["sender"] and nonce[a] == r["nonce"]
            and new == (r["contract"] is not None)
            and (a == 0) == (new or publish)
            and r["accepted"] == (r["refused"] is None)
            and r["preview"] == ((2 if publish else 3 - a) if r["accepted"] and not new else None),
            "sender, preview or decision",
        )
        nonce[a] += 1
        n = i + len(gaps) + 1
        if r["number"] == n + 1:
            slot = SLOTS[len(gaps)]
            expected = "prepare" if len(stops) > 1 else "advance" if slot == 6064 else "handover"
            check(fn == expected and 0 <= r["timestamp"] - (CLOCK + (slot + 22) * 300 + 60) <= 2,
                  "native clock")
            gaps.append(n)
            n += 1
        check(r["number"] == n and r["timestamp"] >= clock and r["dataFile"] == f"{n}.bin", "order")
        clock = r["timestamp"]
        body = checked(folder, r["dataFile"], r["sha256"])
        check(
            len(body) == r["size"] <= 125000 and hx(keccak(body)) == r["calldata"]
            and r["nonzero"] == len(body) - body.count(0) and 0 < r["gas"] <= LIMIT, "payload",
        )
        if new:
            name = NAMES[i]
            code = spec["sizes"][name]
            size = code["sizes"][0]
            check(
                r["action"] == name + ".constructor" and not r["to"] and r["accepted"]
                and r["returnHash"] == doc["runtime"][name]
                and len(body) == size + (2016 if i == 13 else 0)
                and keccak(body[:size]).hex() == code["creation"], "deployment",
            )
        else:
            check(r["to"] == rows[13]["contract"] and r["action"] == "R20Medium." + fn, "controller")
        frames.append((r, body))
    digest, initial, *helpers = read(SCHEMA, frames[13][1][-2016:])
    check(
        digest.hex() == boot and digest == keccak(encode([SCHEMA[1]], [initial]))
        and helpers == [r["contract"] for r in rows[:3]], "bootstrap",
    )
    check(len(gaps) == 22 and frames[-1][1] == frames[-2][1]
          and rows[-2]["accepted"] and rows[-1]["refused"] == "BadSequence()", "terminal")
    return case, doc, frames, gaps, initial


if __name__ == "__main__":
    for label in CASES:
        print(label, inputs(label)[0].source, flush=True)
