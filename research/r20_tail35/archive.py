"""Pin the measured profiles before reading their numbered requests."""

from eth_abi import encode
from eth_hash.auto import keccak

from reader.codec import check
from research.r20_large_input.source import pins
from research.r20_large_meter.evidence import SCHEMA, read
from research.r20_resume.archive import CONTROLLER, payload
from research.r20_tail_resume.archive import load
from tools.r19.shs_cost import hx

BUILD = "74548608dedf9e67942ac8ac0f85861e36d941194150acc8e19fc67924f5be05"
REFERENCE = "47cfb8a4f85357d6049c2cb4304f76bb3ca1bac7e54cadca353f51491d098e13"
GROUPS = {
    "race35": "6715e228b07da0a9cc2d3de6ab8d56d3381e53ccfff47e1c30d564ee69a7089a",
    "split35": "d30ad7c9010215758b5d6c8fa498ab314428147b50377eb312c226cdf1cd9350",
    "four35": "c09c2b4615ca8e88debe2e54c382d383f24ad4a5325727c7df143902d06b4480",
    "direct35": "2bafa277e73ed8bcedaab5b2ab032c21cfba688c32b9a01ea65e93ee8f21be12",
}

LARGE_BUILD = "37f2b0b5e0c9191456b85f1932466930af4a781b373f28a87b0fbd88e2a81b25"
LARGE_REFERENCE = "8e03dc71134a0a84afef5e76cda8a6e45822d1636448dfefb0786046efb72c1d"
LARGE_GROUPS = {
    "race35": "7dbba0c75f07a0f3963e67290aac65c82774df76a98b89b8da4200e0e39603f8",
    "split35": "08e97d766e18ffdfea2e3315def1bae4b961eab95d1f67693f14cde6ed291418",
    "smallsteps35": "f91da47bbc811ef662b8fb210f735c0885cbfe46823e7b0b0187bf068e3fe24a",
}


# The terminal runs occupy separate folders from V35. Their aggregate
# manifests cover both population sizes, bytecode, oracles and schedules.
MANIFESTS = {
    36: ("unit36", "b89daca2e74f356993906d8f86673a8fc75b2481f0fc01b47fb6b8ea344e633d"),
    37: (
        "direct37",
        "4a6ef2ffe47e46f776eff4c2eaf35fcd08e03ff7835fccdd180d53c00faf8c9b",
    ),
    38: (
        "tally38-run",
        "e176fc8044d8f1384e68838a5ae1436b841c2376f19f50d3c8f99685667b3e13",
    ),
    39: (
        "page39-run",
        "4eecfb0fd60aa8ff863761eda6bf25397c2c08fe8fcfd27497a083c6313a7a05",
    ),
}
VERSIONS = (35, *MANIFESTS)


def profile(base, version, seats, large_build):
    check(version in VERSIONS and seats in (256, 1024), "unknown lab profile")
    if version == 35:
        if seats == 1024:
            check(large_build is not None, "missing large V35 build")
            return LARGE_GROUPS, large_build, LARGE_BUILD
        check(large_build is None, "conflicting V35 population")
        return GROUPS, base / "s35", BUILD
    check(large_build is None, "build selected by manifest")
    label, expected = MANIFESTS[version]
    records = load(base / "evidence-pins.json", expected)
    routes = (
        ("direct", "split", "race", "four")
        if seats == 1024
        else ("direct", "split", "race")
    )
    names = [f"{kind}{seats}" for kind in routes]
    groups = {k: records[f"{label}/{k}/summary.json"] for k in names}
    build = f"c{seats}"
    return groups, base / build, records[f"{label}/{build}/build.json"]


def case(base, group, mode, large_build=None, *, version=35, seats=None):
    seats = seats or (1024 if large_build else 256)
    groups, location, stamp = profile(base, version, seats, large_build)
    index = load(base / group / "summary.json", groups[group])
    build = load(location / "build.json", stamp)
    check(
        build == index["build"]
        and build["version"] == version
        and build["seats"] == seats,
        "profile build",
    )
    folder = base / group / mode
    digest = index["cases"][mode]["receipts"]
    trace = load(folder / "run.json", digest)
    rows = {r["number"]: r for r in trace["receipts"]}
    check(
        len(rows) == len(trace["receipts"])
        and trace["profile"] == mode
        and trace["version"] == version
        and index["stops"] == trace["stops"],
        "wrong run",
    )
    check(
        all(
            trace["runtime"][k] == "0x" + item["runtime"]
            for k, item in build["sizes"].items()
        ),
        "build runtime",
    )
    boot, initial, *helpers = read(SCHEMA, payload(folder, rows[14])[-63 * 32 :])
    native = pins(build["seats"])
    check(
        boot.hex() == build["bootstrap"] == native["bootstrap"]
        and initial[2].hex() == native["anchorRoot"]
        and boot == keccak(encode([SCHEMA[1]], [initial]))
        and helpers == [rows[i]["contract"] for i in (1, 2, 3)],
        "constructor",
    )
    prev = {"race": 264, "seed": 264, "full": 0, "reuse": 0, "release": 5736}[mode]
    previous = trace["publications"][0]["root"] if prev else hx(initial[2])
    front, selected = trace["frontiers"][-2:]
    check(
        front["slot"] == 6024
        and selected["slot"] == 6064
        and trace["publications"][-1]["root"] == selected["root"],
        "route",
    )
    pin = {
        "chainId": 31337,
        "verifierVersion": version,
        "seats": build["seats"],
        "stops": trace["stops"],
        "bootstrap": hx(boot),
        "network": hx(initial[-1][0]),
        "scheduleRoot": hx(initial[4][-1]),
        "controller": {
            "address": CONTROLLER,
            "runtimeHash": trace["runtime"]["R20Medium"],
        },
        "modules": "0x" + build["modules"],
        "previousHeight": prev,
        "previousRoot": previous,
        "frontierRoot": front["root"],
        "selectedRoot": selected["root"],
    }
    return trace, rows, pin, folder, digest
