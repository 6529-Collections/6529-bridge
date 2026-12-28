"""Authenticate one explicitly pinned V32 packet set before offline execution."""

import json
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from eth_abi import encode

from research.r20_large_meter.evidence import SCHEMA, read
from research.r20_large_meter.meter import LIMIT, NAMES, ROOT, USERS, check, m

OUT = ROOT / "meter32-first"
CLOCK = 1792454400
SLOTS = (*range(264, 6025, 288), 6064)


@dataclass(frozen=True)
class Case:
    seats: int
    run: str
    source: str
    build: str
    compiled: str
    bootstrap: str
    artifact: str
    summary: str


# New profiles require a separately checked build, receipt set and bootstrap.
CASES = MappingProxyType(
    {
        "race256": Case(
            256,
            "direct30/race32/race",
            "670e5b9f8613be47a644414eede1b0532c22e913a74a72e62238edff556577e6",
            "direct30/c32",
            "2724126ca318180ae84d8569ea979bd29b3e666317305a36a5094e294a033b81",
            "047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83",
            "84c0525c6db7c6c28f7ecccdb3b6fe02d8c1e43f37d15ffa9442c7c900ad7640",
            "eb6691d71247579e44cc6e5c115363546bc7c1a4eeab7d93f13063b084cf8c89",
        )
    }
)


def checked(root, name, digest):
    path = root / name
    check(path.resolve() == path and path.is_relative_to(ROOT), "archive path")
    return m.read(path, digest)


def inputs(label):
    case = CASES[label]
    n = case.seats
    doc = json.loads(checked(ROOT / case.run, "run.json", case.source))
    spec = json.loads(checked(ROOT / case.build, "build.json", case.compiled))
    summary = json.loads(
        checked((ROOT / case.run).parent, "summary.json", case.summary)
    )
    check(
        summary["build"] == spec
        and summary["cases"]["race"]
        == dict(receipts=case.source, publications=doc["publications"], **doc["costs"])
        and summary["stops"] == doc["stops"],
        "input summary",
    )
    check(
        json.loads(
            (
                Path(__file__).resolve().parents[1] / "r20_catchup/carry.json"
            ).read_bytes()
        )[str(n)]
        == case.compiled,
        "compiler pin",
    )
    check(
        doc["version"] == spec["version"] == 32
        and spec["seats"] == n
        and n % 32 == 0
        and spec["bootstrap"] == case.bootstrap
        and doc["profile"] == "race",
        "case",
    )
    stops = doc["stops"]
    check(
        len(stops) > 1
        and sorted(set(stops)) == stops
        and 0 < stops[0]
        and stops[-1] == 8,
        "frame partition",
    )
    check(
        [p["slot"] for p in doc["frontiers"]] == list(SLOTS)
        and len(doc["transitions"]) == 21
        and [(p["from"], p["to"]) for p in doc["publications"]]
        == [(0, 264), (264, 6024), (6024, 6064)],
        "frontiers",
    )
    check(
        doc["runtime"] == {k: "0x" + spec["sizes"][k]["runtime"] for k in NAMES}
        and m.keccak(b"".join(m.raw(doc["runtime"][k]) for k in NAMES[:-1])).hex()
        == spec["modules"],
        "modules",
    )
    rows = doc["receipts"]
    frames = []
    gaps = []
    nonce = [0] * len(USERS)
    clock = CLOCK
    start = 0
    for i, r in enumerate(rows):
        actor = r["seat"]
        check(
            actor in range(len(USERS))
            and r["sender"] == USERS[actor]
            and r["nonce"] == nonce[actor],
            "actor",
        )
        nonce[actor] += 1
        creation = i < len(NAMES)
        check(
            r["accepted"] == (r["refused"] is None)
            and creation == (r["contract"] is not None),
            "verdict",
        )
        if r["accepted"] and r["action"] == "R20Medium.prepare":
            if not start:
                slot = SLOTS[len(gaps)]
                check(
                    0 <= r["timestamp"] - (CLOCK + 300 * (slot + 23) + 60) <= 2,
                    "native clock",
                )
                gaps.append(i + 1 + len(gaps))
            start = (start + 1) % (len(stops) - 1)
        number = i + 1 + len(gaps)
        check(
            r["number"] == number
            and r["timestamp"] >= clock
            and r["dataFile"] == f"{number}.bin",
            "block sequence",
        )
        clock = r["timestamp"]
        data = checked(ROOT / case.run, f"{number}.bin", r["sha256"])
        check(
            len(data) == r["size"] <= 125000
            and len(data) - data.count(0) == r["nonzero"]
            and m.hx(m.keccak(data)) == r["calldata"]
            and 0 < r["gas"] <= LIMIT,
            "data",
        )
        if creation:
            name = NAMES[i]
            module = spec["sizes"][name]
            size = module["sizes"][0]
            check(
                r["accepted"]
                and actor == 0
                and r["action"] == name + ".constructor"
                and not r["to"]
                and r["returnHash"] == doc["runtime"][name],
                "deployment",
            )
            check(
                len(data) == size + (2016 if i == len(NAMES) - 1 else 0)
                and m.keccak(data[:size]).hex() == module["creation"],
                "init",
            )
        else:
            check(
                r["to"] == rows[len(NAMES) - 1]["contract"]
                and r["action"].startswith("R20Medium."),
                "controller",
            )
            publish = r["accepted"] and r["action"] == "R20Medium.publishFix"
            check(
                (actor == 0) == publish
                and r["preview"]
                == ((2 if publish else 3 - actor) if r["accepted"] else None),
                "replacement",
            )
        frames.append((r, data))
    check(len(gaps) == 22 and not start, "gaps")
    boot, initial, *helpers = read(SCHEMA, frames[len(NAMES) - 1][1][-2016:])
    check(
        boot.hex() == case.bootstrap
        and boot == m.keccak(encode([SCHEMA[1]], [initial]))
        and helpers == [r["contract"] for r in rows[:3]],
        "bootstrap",
    )
    return case, doc, frames, gaps, initial
