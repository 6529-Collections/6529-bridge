"""Bind the exact race, build and source context before starting a lab."""

import json
from hashlib import sha256

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_large_meter.evidence import ANCHOR, SCHEMA, read
from research.r20_resume.archive import CONTROLLER, payload
from tools.r19.shs_cost import hx

SUMMARY = "46718cfa4accf3dccbc13565da01224c4e551db16ce11c2168fab229f3973154"
RUN = "63ae2389afa4040fb81cca4f86f839657c84ae88f67c54cef9d8ab6393669568"
BUILD = "e3e63af9eae7355cd170b5ba19783ff49dfbfdac4720bfd9a4da1d9204e13b36"


def load(path, digest):
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest, "sealed input changed")
    return json.loads(data)


def policy(folder, build):
    summary = load(folder.parent / "summary.json", SUMMARY)
    trace = load(folder / "run.json", RUN)
    lab = load(build / "build.json", BUILD)
    check(
        summary["build"] == lab
        and summary["cases"]["race"]["receipts"] == RUN
        and lab["seats"] == 256
        and lab["version"] == trace["version"] == 34
        and trace["stops"] == [4, 8],
        "V34 trace",
    )
    rows = {r["number"]: r for r in trace["receipts"]}
    init = payload(folder, rows[14])
    boot, initial, *helpers = read(SCHEMA, init[-63 * 32 :])
    check(
        hx(boot) == ANCHOR["split"]
        and boot.hex() == lab["bootstrap"]
        and boot == keccak(encode([SCHEMA[1]], [initial]))
        and helpers == [rows[i]["contract"] for i in (1, 2, 3)],
        "genesis",
    )
    previous, frontier, final = trace["publications"]
    check(
        [e["to"] for e in trace["publications"]] == [264, 6024, 6064]
        and [rows[n]["seat"] for n in (118, 121, 137, 138)] == [1, 0, 2, 1],
        "fixed race",
    )
    pin = {
        "chainId": 31337,
        "verifierVersion": 34,
        "bootstrap": hx(boot),
        "network": hx(initial[-1][0]),
        "scheduleRoot": hx(initial[4][-1]),
        "controller": {
            "address": CONTROLLER,
            "runtimeHash": trace["runtime"]["R20Medium"],
        },
        "modules": "0x" + lab["modules"],
        "previousRoot": previous["root"],
        "frontierRoot": frontier["root"],
        "selectedRoot": final["root"],
    }
    return trace, rows, pin
