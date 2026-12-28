"""Run the pinned V34 race with the V32 interpreter loop and new input checks."""

import json
import shutil
from pathlib import Path
from unittest.mock import patch

from eth_abi import encode
from eth_hash.auto import keccak

from research.r20_large_meter.evidence import ENVELOPE, SCHEMA, hx, read, word
from research.r20_large_meter.meter import LIMIT, NAMES, ROOT, USERS, check, m
from research.r20_progress_meter import meter as driver
from research.r20_progress_meter.evidence import arguments
from research.r20_progress_meter.slots import layout
from research.r20_progress_meter.source import CLOCK, SLOTS, Case, checked

OUT = ROOT / "meter34"
CASE = Case(
    256,
    "frames34/race34/race",
    "63ae2389afa4040fb81cca4f86f839657c84ae88f67c54cef9d8ab6393669568",
    "frames34/w1",
    "e3e63af9eae7355cd170b5ba19783ff49dfbfdac4720bfd9a4da1d9204e13b36",
    "047bc274dc7a3e47a207a52af74fc82edcfa2622908efef05b1ace8f85f95e83",
    "75bda5f42156debe636cc1f511c98144f1c8ec5bb62b0882388a895582910320",
    "46718cfa4accf3dccbc13565da01224c4e551db16ce11c2168fab229f3973154",
)


def reserve(n):
    check(OUT.resolve() == OUT and OUT.is_dir(), "isolated output")
    used = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    check(
        used + n < 10 * 2**20 and shutil.disk_usage(OUT).free - n > 8 * 2**30, "reserve"
    )


def packet(r, data):
    (payload,) = arguments(r["action"].split(".")[-1], data)
    return read(ENVELOPE, payload)


def inputs(label="race"):
    check(label == "race", "profile")
    folder = ROOT / CASE.run
    doc = json.loads(checked(folder, "run.json", CASE.source))
    spec = json.loads(checked(ROOT / CASE.build, "build.json", CASE.compiled))
    summary = json.loads(checked(folder.parent, "summary.json", CASE.summary))
    compiled = json.loads(
        (Path(__file__).resolve().parents[1] / "r20_catchup/frames.json").read_bytes()
    )
    check(
        compiled["256"] == CASE.compiled
        and spec["version"] == doc["version"] == 34
        and spec["seats"] == 256
        and spec["bootstrap"] == CASE.bootstrap,
        "build",
    )
    check(
        doc["profile"] == label
        and summary["stops"] == doc["stops"] == [4, 8]
        and summary["build"] == spec
        and summary["cases"][label]
        == dict(receipts=CASE.source, publications=doc["publications"], **doc["costs"]),
        "summary",
    )
    check(
        doc["runtime"] == {k: "0x" + spec["sizes"][k]["runtime"] for k in NAMES}
        and keccak(b"".join(m.raw(doc["runtime"][k]) for k in NAMES[:-1])).hex()
        == spec["modules"],
        "modules",
    )
    rows = doc["receipts"]
    check(
        len(rows) == 116
        and sum(r["accepted"] for r in rows) == 90
        and [r["slot"] for r in doc["frontiers"]] == list(SLOTS)
        and [(p["from"], p["to"]) for p in doc["publications"]]
        == [(0, 264), (264, 6024), (6024, 6064)],
        "trace",
    )
    frames = []
    gaps = []
    nonce = [0] * 3
    clock = CLOCK
    for i, r in enumerate(rows):
        actor = r["seat"]
        check(
            actor in range(3)
            and r["sender"] == USERS[actor]
            and r["nonce"] == nonce[actor],
            "actor",
        )
        nonce[actor] += 1
        new = i < len(NAMES)
        check(
            r["accepted"] == (r["refused"] is None)
            and new == (r["contract"] is not None),
            "verdict",
        )
        if r["action"] == "R20Medium.prepare" and r["accepted"]:
            slot = SLOTS[len(gaps)]
            gaps.append(i + 1 + len(gaps))
            check(
                0 <= r["timestamp"] - (CLOCK + (slot + 22) * 300 + 60) <= 2,
                "support time",
            )
        n = i + len(gaps) + 1
        check(
            r["number"] == n
            and r["dataFile"] == f"{n}.bin"
            and r["timestamp"] >= clock,
            "clock",
        )
        clock = r["timestamp"]
        data = checked(folder, r["dataFile"], r["sha256"])
        check(
            hx(keccak(data)) == r["calldata"]
            and len(data) == r["size"] <= 125000
            and len(data) - data.count(0) == r["nonzero"]
            and 0 < r["gas"] <= LIMIT,
            "calldata",
        )
        if new:
            name = NAMES[i]
            code = spec["sizes"][name]
            size = code["sizes"][0]
            check(
                r["action"] == name + ".constructor"
                and actor == 0
                and not r["to"]
                and r["returnHash"] == doc["runtime"][name]
                and len(data) == size + (2016 if i == 13 else 0)
                and keccak(data[:size]).hex() == code["creation"],
                "deployment",
            )
        else:
            publish = n == 121
            check(
                r["to"] == rows[13]["contract"]
                and (actor == 0) == publish
                and r["preview"]
                == ((2 if publish else 3 - actor) if r["accepted"] else None),
                "relay",
            )
            if r["accepted"] and r["action"] in (
                "R20Medium.prepare",
                "R20Medium.handover",
                "R20Medium.advance",
            ):
                (link,), weights, memo, lo, hi = packet(r, data)
                check(len(weights) == 2304, "weights")
                if lo == 0:
                    check(
                        hi == 4
                        and len(link[-1]) == 7
                        and not memo
                        and len(link[5]) in (9, 13),
                        "full",
                    )
                    full = link
                else:
                    digest = keccak(encode([ENVELOPE[0]], [(full,)]))
                    check(
                        (lo, hi) == (4, 7)
                        and memo
                        and link
                        == (*full[:2], digest, (), (), (full[5][8],), full[-1][4:]),
                        "remaining frames",
                    )
        frames.append((r, data))
    check(
        len(gaps) == 22
        and rows[-2]["number"] == 137
        and rows[-2]["size"] == 15780
        and frames[-2][1] == frames[-1][1],
        "endpoint",
    )
    boot, initial, *helpers = read(SCHEMA, frames[13][1][-2016:])
    check(
        boot.hex() == CASE.bootstrap
        and boot == keccak(encode([SCHEMA[1]], [initial]))
        and helpers == [r["contract"] for r in rows[:3]],
        "bootstrap",
    )
    return CASE, doc, frames, gaps, initial


def keys(case, doc, frames):
    slots = layout(case, doc["runtime"]["R20Medium"])
    r, d = frames[-2]
    (link,), weights, _, start, _ = packet(r, d)
    s = link[0][1]
    day = 20746 + s[2] // 288
    scope = keccak(
        word(int(r["to"], 16))
        + m.raw(case.bootstrap)
        + word(34)
        + m.raw(doc["publications"][1]["root"])
        + word(6024 + 22)
        + word(day)
        + s[11]
        + keccak(weights)
        + link[2]
    )
    result = {
        k: word(slots[k])
        for k in ("lastHeight", "supportedSlot", "accepted", "published")
    }
    result["authority"] = keccak(word(day) + word(slots["authorized"]))
    result["tag"] = keccak(word(start) + keccak(scope + word(slots["progress"])))
    for p in doc["publications"]:
        result[str(p["to"])] = keccak(m.raw(p["root"]) + word(slots["observation"]))
    return result


def run():
    # Process-local transport bindings only. Interpreter, transaction limits,
    # origin handling and the two replacement calls remain identical.
    with patch.multiple(driver, inputs=inputs, keys=keys, reserve=reserve, OUT=OUT):
        driver.replay("race")


if __name__ == "__main__":
    run()
