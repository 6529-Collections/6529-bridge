"""Rebuild the split link at normal repository settings, without touching prior builds."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

from reader.codec import check
from research.many_link.build import ROOT, SELECTORS, generate, replace
from research.slice_link.build import _adapt, _original
from research.small_link import BRIDGE, HELPERS
from research.small_link.build import MIB, PIN, part, split

PINS = {
    1000: PIN,
    2000: "98d7696a850ff280ac309c2e6aa9a446cecd40a34af9e0fd554a4d8164ba8b37",
    4096: "bd826564040a4136792a52210ddc194214a28ef43cce140b3966a06c3cd5f2e7",
}


def budget(root):
    check(shutil.disk_usage(root).free > 19 * (1 << 30) + 12 * MIB, "insufficient free space")
    check(sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) < 128 * MIB, "build cap")


def wide_split(source, op, seats):
    # Normalize only the identifiers and replacement sites expected by
    # the 1,000-seat splitter. Preserve the wide verifier's roster checks.
    width = seats // 8
    source = source.replace("ManyOpenings", "ThousandOpenings")
    source = replace(source, 'import {ThousandOpenings} from "./ThousandOpenings.sol";',
                     'import {ThousandOpenings, ActiveSeats} from "./ManyOpenings.sol";')
    source = replace(source, f"d.opened() != {(seats + 99) // 100}", "d.opened() != 10")
    op = replace(op, "contract ManyOpenings", "contract ThousandOpenings")
    weights = part(op, "    function _weights(", "    function _mask(")
    op = replace(op, f"return (head, weight, new bytes({width}));", "return (head, weight, new bytes(125));")
    source, op = split(source, op)
    source = replace(source, "d.opened() != 25", f"d.opened() != {(seats + 39) // 40}")
    source = replace(source, "return (head, weight, new bytes(125), commitment);",
                     f"return (head, weight, new bytes({width}), commitment);")
    source = replace(source, "    function project(", weights + "    function project(")
    return source, op


def build(work, seats):
    dest = Path(work).resolve()
    check(not dest.exists() and not dest.is_relative_to(ROOT) and seats in PINS, "expected fresh bounded build")
    budget(dest.parent)
    if seats == 1000:
        _original(dest)
        base = dest / "research/thousand_link/ThousandLink.sol"
    else:
        generate(dest, seats)
        base = dest / "research/many_link/ManyLink.sol"
    slices = (ROOT / "research/slice_link/Slices.sol").read_bytes()
    check(sha256(slices).hexdigest() == "c726b3bb94960ac3789ddd35678b67ab2a0900f6e6a69f85af8bd91fa4bf77b0",
          "wrong slice encoding")
    helpers = dest / "research/slice_link"
    helpers.mkdir()
    (helpers / "Slices.sol").write_bytes(slices)
    link = base.with_name("SliceLink.sol")
    link.write_text(_adapt(base.read_text(), base.stem, seats), newline="\n")
    subprocess.run(["forge", "fmt", str(link)], cwd=dest, stdin=subprocess.DEVNULL, check=True)
    check(sha256(link.read_bytes()).hexdigest() == PINS[seats], "wrong pre-split verifier")
    op = base.with_name("ThousandOpenings.sol" if seats == 1000 else "ManyOpenings.sol")
    if seats == 1000:
        source, openings = split(link.read_text(), op.read_text())
    else:
        source, openings = wide_split(link.read_text(), op.read_text(), seats)
    link.write_text(source, newline="\n")
    op.write_text(openings, newline="\n")
    subprocess.run(["forge", "fmt", str(link), str(op)], cwd=dest, stdin=subprocess.DEVNULL, check=True)
    subprocess.run(["forge", "build", "--offline", "--no-cache", "-j", "2", str(link)],
                   cwd=dest, stdin=subprocess.DEVNULL, check=True)
    out = dest / "work/foundry-out"
    builds = {}
    for name in (*HELPERS, BRIDGE):
        item = out / (op.name if name == HELPERS[0] else link.name) / (name + ".json")
        data = json.loads(item.read_bytes())
        check(data["metadata"]["settings"]["optimizer"] == {"enabled": True, "runs": 200}, "optimizer settings")
        if item.parent.name != name + ".sol":
            place = out / (name + ".sol")
            place.mkdir()
            shutil.copyfile(item, place / item.name)
        init, code = [bytes.fromhex(data[k]["object"][2:]) for k in ("bytecode", "deployedBytecode")]
        tx = len(init) + (768 if name == BRIDGE else 0)
        state = (len(code) + 120 + (64 * 9 if name == BRIDGE else 0)) * 1530
        builds[name] = dict(init=len(init), runtime=len(code), txBytes=tx, stateGas=state,
                            runtimeSha256=sha256(code).hexdigest(), assetSha256=sha256(item.read_bytes()).hexdigest())
        print(seats, name, tx, len(code), state, flush=True)
    (dest / "sizes.json").write_text(json.dumps(builds, indent=2))
    actual = {k.split("(")[0]: v for k, v in data["methodIdentifiers"].items()}
    check(dict(SELECTORS, votes="ca0420db").items() <= actual.items(), "changed wire")
    check(all(row["txBytes"] <= 49152 and row["stateGas"] < 15000000 for row in builds.values()), "size cap")
    budget(dest.parent)
    return out


if __name__ == "__main__":
    build(sys.argv[1], int(sys.argv[2]))
