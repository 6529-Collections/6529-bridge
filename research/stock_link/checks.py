"""Supplementary Forge controls. Signed evidence is read from the sealed synthetic prefix only."""

import json
import subprocess
from hashlib import sha256

from eth_abi import encode

from reader.codec import check
from tools.r19 import native_relay as wire
from tools.r19.sepolia import raw

from .build import DELAY, HERE, replace


def windows(work):
    code = (work / DELAY).read_text()
    # Exercise the exact generated bodies, without exposing an entry point on the verifier.
    snippets = code[
        code.index("    function _day(") : code.index("    function _fields(")
    ]
    snippets += code[
        code.index("    function _bound(") : code.index("    function _vote(")
    ]
    test = replace(
        (HERE / "Window.t.sol.in").read_text(), "    // INSERT_IMPLEMENTATION", snippets
    )
    (work / DELAY).with_name("Window.t.sol").write_bytes(test.encode())


def fixtures(work, directory):
    from research.stock_index import Pin
    from research.stock_recovery.builder import Builder, encode_link
    from research.stock_windows import Reader

    seal = Pin(
        20232, "e279b836393b21175204d6bb9bec180430328cd4313024cfb1162d02bb0bdb1e"
    )
    src = Reader.open(directory, seal)
    builder = Builder(src)
    earlier, short = builder.route(1)
    route, last = builder.route(7)
    check(
        route["handover"][:1] == earlier["handover"]
        and short["height"] == 2880
        and last["height"] == 20160
        and last["weight"] == 4,
        "different interrupted route",
    )
    prepared = []
    grant = (src.start[2], 0, 0)
    for selected in route["handover"]:
        prepared.append(encode_link(builder.link(selected, grant)))
        grant = (raw(selected["root"]), selected["height"], selected["epoch"])
        if len(prepared) == 1:
            first = grant
    check(route["handover"][-1]["frames"] == 17, "expected second endorsement step")
    output = work / "fixtures"
    output.mkdir()
    (output / "prepare.bin").write_bytes(encode(["bytes[]"], [prepared]))
    (output / "start.bin").write_bytes(
        encode([wire.START, "bytes32"], [builder.start, raw(last["root"])])
    )
    for name, selected, origin, accepted in (
        ("short", short, first, 0),
        ("same", short, first, first[1]),
        ("stale", last, grant, 0),
        ("resume", last, grant, short["height"]),
    ):
        (output / (name + ".bin")).write_bytes(
            encode_link(builder.link(selected, origin, accepted))
        )
    pins = json.loads((HERE / "fixtures.json").read_bytes())
    check(
        {p.name: sha256(p.read_bytes()).hexdigest() for p in output.iterdir()} == pins,
        "signed interruption inputs differ",
    )
    (work / DELAY).with_name("Interruption.t.sol").write_bytes(
        (HERE / "Interruption.t.sol.in").read_text().encode()
    )


def run(work, directory):
    windows(work)
    if directory:
        fixtures(work, directory)
    subprocess.run(
        [
            "forge",
            "test",
            "--root",
            str(work),
            "--offline",
            "-j",
            "2",
            "--out",
            "work/test-out",
            "--cache-path",
            "work/test-cache",
            "-vv",
        ],
        cwd=work,
        check=True,
        stdin=subprocess.DEVNULL,
    )
