"""Build a fixed local consumer that uses cached public keys for the same ballot checks."""

import re
import subprocess
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.scale_draw import build as draw
from tools.r19.scale_link import FACTORY
from tools.r19.sepolia import ROOT

POINTS = bytes.fromhex(
    "4a3c329b62c021e4713d025d582be68a696b7f9ff79a03ff63580cc6495504de"
)
FAST = bytes.fromhex("a1bf704026b46a29261b8e14cae6733cc8cfb952f85f5f31f8029097b62df876")
FAST_SOURCE = "research/scale_fast/FastVote.sol"
ROSTER = "test/r19/scale/UnitRoster.sol"
BASE = "test/r19/scale/UnitLink.sol"
PINNED = {
    BASE: "4c1897a546345887d2d20829cf44f373c6af6fe08c2b3665080e98f26c693e06",
    "research/scale_points/PageVote.sol": "d2408b12a53cb8af4be75ea44bcc73f0c0e82354348f68cdd9197cd31ec1b460",
    "research/scale_cached/PointFactory.sol": "da9882cf5e8a94df4a55c681a91572b554b9b17cfc24d3ceda713fd76ab0a413",
}
TARGETS = [
    BASE,
    "research/scale_cached/PointFactory.sol",
    "test/r19/state/StateFacts.sol",
]


def consumer(text, fast=False):
    """The factory ABI is the same. Separate both its code identity and the consumer pin."""
    name, factory = ("UnitFastLink", FAST) if fast else ("UnitPageLink", POINTS)
    for before, after in (
        (FACTORY.hex(), factory.hex()),
        ("6529.UnitLink.v1", f"6529.{name}.v1"),
    ):
        check(text.count(before) == 1, "unexpected original consumer")
        text = text.replace(before, after)
    return text


def sources(root, fast=False):
    root = root.resolve()
    pending = [root / path for path in ["foundry.toml", *TARGETS]]
    done = {}
    pins = {**PINNED, ROSTER: draw.ORIGINAL}
    if fast:
        del pins["research/scale_points/PageVote.sol"]
        pins[FAST_SOURCE] = (
            "e078bce51d5b57fa3510524738a7e1aab8928ff85db9db484afbd7bcc6494067"
        )
    while pending:
        path = pending.pop()
        key = path.relative_to(root).as_posix()
        if key in done:
            continue
        data = path.read_text(encoding="utf8")
        if key in pins:
            check(
                sha256(data.encode()).hexdigest() == pins[key],
                "different original " + key,
            )
        if fast and key == ROSTER:
            data = draw.sized(draw.unroll(draw.paired(draw.code_cache(data), True)))
            check(
                sha256(data.encode()).hexdigest()
                == "2221e5d3170223795f7d34737d325cb3ff8a322380a23cfc43432d2867390a6d",
                "changed draw",
            )
        if fast and key == TARGETS[1]:
            data = data.replace(
                "../scale_points/PageVote.sol", "../scale_fast/FastVote.sol"
            )
            data = data.replace("PageVote", "FastVote")
        done[key] = consumer(data, fast) if key == BASE else data
        if key.endswith(".sol"):
            imports = re.findall(r'^import\s+[^;]*?"([^"]+)"\s*;', data, re.MULTILINE)
            pending.extend((path.parent / name).resolve() for name in imports)
    check(pins.keys() <= done.keys(), "missing dependency")
    return done


def build(target, fast=False):
    target = Path(target).resolve()
    target.mkdir(exist_ok=False)
    for name, data in sources(ROOT, fast).items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode())
    subprocess.run(
        ["forge", "build", "--offline", "--root", str(target), "-j", "2", *TARGETS],
        cwd=target,
        stdin=subprocess.DEVNULL,
        check=True,
    )
    return target / "work/foundry-out"
