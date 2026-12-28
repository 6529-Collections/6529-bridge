"""Conditional V39 direct calls, paired only with the equivalent V36 closed case."""

import json
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

from eth_hash.auto import keccak

from research.r20_large_meter.evidence import hx, word
from research.r20_large_meter.meter import LIMIT, NAMES, check, m, priority
from research.r20_pick_meter import meter as driver
from research.r20_pick_meter import unit36
from research.r20_pick_meter.source import checked
from research.r20_progress_meter import slots
from research.r20_progress_meter.evidence import FIRST, arguments
from research.r20_progress_meter.source import Case

LABEL = "page1024"
OUT = m.BASE / "meter39"
MANIFEST = "4eecfb0fd60aa8ff863761eda6bf25397c2c08fe8fcfd27497a083c6313a7a05"
BASELINE = "9b8aacf905a59e5557c5af24216901a5bb1fe0593145e44473bd174863baa9e7"
CASE = Case(
    1024,
    LABEL,
    "9bc15b3ed9540fdeeb0685371a991a0a7f679137df54156ce481526d30fa8ead",
    "page39-run/c1024",
    "5b4d6c3611f975bb4f2b3679145fe0fda776ecaccf9434820871dd9dda57c100",
    "c6dd73af363bdee03a767c632b7cea9907741b3db889800855c0ae27c9a1c20e",
    "34c9b27e79ee260c4455d6d33f7c0b2d8ec75c0a7a0b89e398d7ac35f54f8950",
    "4eef0c3f531b37f64bce78923072110d2da113861614ed3eb14a9c7e71fb57c4",
)
ORIGINAL_KEYS = driver.keys


def reserve(size):
    check(OUT.is_dir() and OUT.resolve() == OUT, "private target")
    total = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    check(total + size < 35 * 2**20 and shutil.disk_usage(OUT).free - size > 16 * 2**30,
          "space budget")


def baseline():
    base = m.BASE / "meter35"
    reference = json.loads(checked(base, "unit1024.audit.json", BASELINE))
    bills = json.loads(checked(base, "unit1024.result.json", reference["result"]))
    check(reference["program"] == bills["program"] == m.REV, "interpreter version")
    return reference, bills


def inputs(label):
    check(label == LABEL, "only 1024 direct")
    base = m.BASE / "page39-run"
    parent = base / "direct1024"
    folder = parent / "reuse"
    pins = json.loads(checked(base, "evidence-pins.json", MANIFEST))
    versions = Path(__file__).resolve().parents[1] / "r20_catchup/page.json"
    check(pins["page39-run/c1024/build.json"] == CASE.compiled
          == json.loads(versions.read_bytes())["1024"]
          and pins["page39-run/direct1024/summary.json"] == CASE.summary,
          "external build and journal")
    build = json.loads(checked(m.BASE / CASE.build, "build.json", CASE.compiled))
    summary = json.loads(checked(parent, "summary.json", CASE.summary))
    doc = json.loads(checked(folder, "run.json", CASE.source))
    check(build == summary["build"] and build["version"] == doc["version"] == 39
          and build["seats"] == 1024 and build["bootstrap"] == CASE.bootstrap
          and doc["profile"] == "reuse" and summary["stops"] == doc["stops"] == [8]
          and summary["cases"]["reuse"] == dict(
              receipts=CASE.source, publications=doc["publications"], **doc["costs"]),
          "direct manifest")
    check(doc["runtime"] == {k: "0x" + build["sizes"][k]["runtime"] for k in NAMES}
          and keccak(b"".join(m.raw(doc["runtime"][k]) for k in NAMES[:-1])).hex()
          == build["modules"], "module binding")

    # The sealed V36 reader already verifies sender order, nonce, native clock
    # jumps and slot bounds. Compare the new message sequence field by field.
    old, history, calls, gaps, initial = unit36.inputs("unit1024")
    comparison, _ = baseline()
    check(old.bootstrap == CASE.bootstrap and old.source == comparison["source"]
          and doc["frontiers"] == history["frontiers"] and len(calls) == 104,
          "same native case")
    frames = []
    clock = 1792454400
    for i, (r, (before, previous)) in enumerate(zip(doc["receipts"], calls, strict=True)):
        check(all(r[k] == before[k] for k in (
            "sender", "seat", "preview", "nonce", "action", "number", "contract",
            "to", "accepted", "refused", "dataFile")), "call order")
        data = checked(folder, r["dataFile"], r["sha256"])
        check(r["timestamp"] >= clock and 0 < r["gas"] <= LIMIT
              and len(data) == r["size"] <= 125000 and len(data)-data.count(0) == r["nonzero"]
              and hx(keccak(data)) == r["calldata"], "size, digest and time")
        clock = r["timestamp"]
        if r["number"]-1 in gaps:
            slot = doc["frontiers"][gaps.index(r["number"]-1)]["slot"]
            check(0 <= clock - (1792454400 + 300*(slot+22) + 60) <= 2, "native clock jump")
        if i < len(NAMES):
            name = NAMES[i]
            item = build["sizes"][name]
            length = item["sizes"][0]
            check(r["returnHash"] == doc["runtime"][name]
                  and keccak(data[:length]).hex() == item["creation"]
                  and data[length:] == (previous[-2016:] if i == 13 else b""),
                  "creation code and constructor arguments")
        else:
            check(data == previous, "different V36 request")
        frames.append((r, data))
    return CASE, doc, frames, gaps, initial


def artifact(root, name, pin):
    check(root == m.BASE / CASE.build and pin == CASE.artifact and
          name == "lab/work/foundry-out/R20Medium.sol/R20Medium.json", "pinned controller")
    path = root / name
    return checked(path.parent, path.name, pin)


def keys(case, doc, frames):
    with patch.multiple(slots, ROOT=m.BASE, checked=artifact):
        result = ORIGINAL_KEYS(case, doc, frames)
    # Independent 22-day inspection of the concrete V39 book layout.
    for day in range(FIRST, FIRST+22):
        result[f"authority{day}"] = keccak(word(day) + word(24))
        base = int.from_bytes(keccak(word(day) + word(25)), "big")
        for j in range(5):
            result[f"day{day}.{j}"] = word(base+j)
    (registration,) = [data for r,data in frames if r["accepted"]
                       and r["action"] == "R20Medium.register"]
    pairs = arguments("register", registration)[0]
    result["directory"] = keccak(keccak(pairs)+word(48))
    result.update(bootstrap=word(2), acceptedVersion=word(35), publishedVersion=word(44))
    return result


def main(command):
    priority()
    reserve(4*2**20)
    if command == "preflight":
        case, doc, frames, _, _ = inputs(LABEL)
        print(case, len(frames), len(keys(case, doc, frames)))
    elif command == "run":
        check(shutil.disk_usage(OUT).free > 16.3*2**30, "launch threshold")
        # Reuse the same interpreter, call caps, alternate-sender checks and
        # receipt driver. Only files and additional observed keys differ.
        with patch.multiple(driver, inputs=inputs, keys=keys, OUT=OUT, reserve=reserve):
            driver.replay(LABEL)
    else:
        raise ValueError("choose preflight or run")


if __name__ == "__main__":
    main(*sys.argv[1:])
