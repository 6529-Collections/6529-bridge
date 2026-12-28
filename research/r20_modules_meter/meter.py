"""Isolated synthetic V31 replay with the frozen V30 transport and unchanged EELS limits."""

import json
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

from research.r20_catchup_meter import meter as transport
from research.r20_large_meter.meter import LIMIT, NAMES, ROOT, USERS, check, m, priority

SOURCE = ROOT / "direct30/trial31/reuse"
BUILD = ROOT / "direct30/mod2/build.json"
OUT = ROOT / "meter31-first"
COMPILED = Path(__file__).resolve().parents[1] / "r20_catchup/modules.json"
PIN = "a48c70cb6bc62003f9190b6c2bf7fb5c852d3eb5a7c4f01e157ef16c91ebaa64"
CODE = "41b13731d2d78c4e06e7f578fa1679317368319e30e12f32e10af9f958da2d53"


def room(n):
    space = shutil.disk_usage(ROOT).free
    used = sum(x.stat().st_size for x in OUT.rglob("*") if x.is_file())
    check(space - n > 22.15 * 2**30 and used + n < 25 * 2**20, "storage reserve")


def dump(path, doc):
    data = (json.dumps(doc, sort_keys=True) + "\n").encode()
    check(OUT.resolve() == OUT and path.resolve().is_relative_to(OUT), "destination")
    room(len(data))
    with path.open("xb") as f:
        f.write(data)
    return m.digest(data)


def inputs():
    check(
        SOURCE.resolve() == SOURCE
        and BUILD.resolve() == BUILD
        and json.loads(COMPILED.read_bytes())["256"] == CODE,
        "profile",
    )
    spec = json.loads(m.read(BUILD, CODE))
    doc = json.loads(m.read(SOURCE / "run.json", PIN))
    check(
        doc["version"] == spec["version"] == 31
        and spec["seats"] == 256
        and spec["bootstrap"] == transport.ANCHOR
        and doc["profile"] == "reuse"
        and doc["stops"] == [4, 8],
        "case",
    )
    check(
        len(doc["receipts"]) == 102
        and len(doc["frontiers"]) == 22
        and len(doc["transitions"]) == 21
        and len(doc["publications"]) == 1,
        "trace",
    )
    check(
        doc["runtime"] == {k: "0x" + spec["sizes"][k]["runtime"] for k in NAMES},
        "runtime manifest",
    )
    check(
        m.keccak(b"".join(m.raw(doc["runtime"][k]) for k in NAMES[:-1])).hex()
        == spec["modules"],
        "pinned modules",
    )
    frames = []
    gaps = []
    clock = 1792454400
    nonce = [0] * 3
    for i, r in enumerate(doc["receipts"]):
        init = i < 14
        seat = r["seat"]
        check(
            seat in range(3)
            and r["sender"] == USERS[seat]
            and nonce[seat] == r["nonce"],
            "sender",
        )
        nonce[seat] += 1
        check(
            r["accepted"] == (r["refused"] is None)
            and init == (seat == 0) == (r["contract"] is not None),
            "receipt",
        )
        check(
            r["preview"] == (3 - seat if r["accepted"] and not init else None),
            "standby",
        )
        if r["action"] == "R20Medium.prepare":
            slot = doc["frontiers"][len(gaps)]["slot"]
            check(
                0 <= r["timestamp"] - (1792454400 + 300 * (slot + 23) + 60) <= 2,
                "support time",
            )
            gaps.append(i + 1 + len(gaps))
        number = i + 1 + len(gaps)
        check(
            r["timestamp"] >= clock
            and r["number"] == number
            and r["dataFile"] == f"{number}.bin",
            "sequence",
        )
        clock = r["timestamp"]
        data = m.read(SOURCE / f"{number}.bin", r["sha256"])
        check(
            len(data) == r["size"] <= 125000
            and len(data) - data.count(0) == r["nonzero"]
            and m.hx(m.keccak(data)) == r["calldata"]
            and 0 < r["gas"] <= LIMIT,
            "call",
        )
        if init:
            name = NAMES[i]
            module = spec["sizes"][name]
            length = module["sizes"][0]
            check(
                r["accepted"]
                and r["action"] == name + ".constructor"
                and not r["to"]
                and r["returnHash"] == doc["runtime"][name],
                "deployment",
            )
            check(
                len(data) == length + (2016 if i == 13 else 0)
                and m.keccak(data[:length]).hex() == module["creation"],
                "creation",
            )
        else:
            check(
                r["to"] == doc["receipts"][13]["contract"]
                and r["action"].startswith("R20Medium."),
                "target",
            )
        frames.append((r, data))
    check(len(gaps) == 22, "clock gaps")
    return doc, frames, gaps


def run(name):
    priority()
    room(0)
    # Only local Python bindings for inputs, output and provenance are different.
    with patch.multiple(
        transport, inputs=inputs, dump=dump, OUT=OUT, PIN=PIN, CODE=CODE
    ):
        transport.replay(name)


if __name__ == "__main__":
    run(*sys.argv[1:])
