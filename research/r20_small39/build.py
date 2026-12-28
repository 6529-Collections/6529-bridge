"""Retarget the V39 constructor to the independently pinned six-member histories."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from reader.codec import check, parse
from research.long_link.build import replace
from research.r20_catchup import build as base
from research.r20_native import turn
from research.r20_reuse import outbound
from research.r20_routine import budget

STARTS = {"action-c": outbound.PIN, "turn-d": turn.PIN}
FILES = "9d4e5d6a9203f00e9d10b56a40f733ba4d0b2f9a9f1a2de68af337291386e56e"
MANIFEST = Path(__file__).with_name("profiles.json")


def sources(template):
    names = sorted(parse((base.HERE / "predecessor.json").read_bytes())["sources"])
    digest = sha256()
    files = {}
    for name in names:
        body = (template / "lab" / name).read_bytes().replace(b"\r\n", b"\n")
        digest.update((name + " " + sha256(body).hexdigest() + "\n").encode())
        files[name] = body.decode()
    check(digest.hexdigest() == FILES, "different generated sources")
    return files


def spec(work, name):
    result = base.spec(work, 1024, 39)
    result.update(seats=6, bootstrap=STARTS[name].hex())
    return result


def verify(work, name):
    data = (work / "build.json").read_bytes()
    check(
        sha256(data).hexdigest() == parse(MANIFEST.read_bytes())[name]
        and parse(data) == spec(work, name),
        "different small V39 profile",
    )
    return parse(data)


def init(work):
    artifact = base.previous.artifact(
        work / "lab/work/foundry-out", base.NAME, base.NAME
    )
    return bytes.fromhex(artifact["bytecode"]["object"][2:]), artifact["abi"]


def build(template, work, name):
    baseline = base.verify(template, 1024, 39)
    original = bytes.fromhex(baseline["bootstrap"])
    pin = STARTS[name]
    files = sources(template)
    budget.fresh(work, [template])
    lab = work / "lab"
    for item, text in files.items():
        if item == base.HOST:
            text = replace(
                text, "expected != 0x" + original.hex(), "expected != 0x" + pin.hex()
            )
        base.previous.wide.v25.put(lab, item, text)
    base.previous.compile_lab(lab)
    result = spec(work, name)
    old, abi = init(template)
    new, after = init(work)
    check(
        result["modules"] == baseline["modules"]
        and all(result["sizes"][k] == baseline["sizes"][k] for k in base.MODULES)
        and result["sizes"][base.NAME]["runtime"]
        == baseline["sizes"][base.NAME]["runtime"]
        and abi == after
        and old.count(original) == 1
        and old.replace(original, pin) == new,
        "only constructor bootstrap may change",
    )
    data = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    with (work / "build.json").open("xb") as f:
        f.write(data)
    print(name, sha256(data).hexdigest(), result["sizes"][base.NAME], flush=True)
    budget.space(work)
    if MANIFEST.exists():
        verify(work, name)


if __name__ == "__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("template", type=Path)
    cmd.add_argument("work", type=Path)
    cmd.add_argument("name", choices=STARTS)
    args = cmd.parse_args()
    build(args.template.resolve(), args.work.resolve(), args.name)
