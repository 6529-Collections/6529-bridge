"""Build V30 through V39 catch-up experiments on a pinned V29 source tree."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check, parse
from research.long_link.build import replace
from research.r20_fast64.build import portion
from research.r20_large import build as previous

from . import early
from .carry import stable
from .modules import move

HERE = Path(__file__).resolve().parent
HOST = previous.pages.C
PERMIT = previous.pages.P
MODULES = previous.MODULES
NAME = previous.NAME
MANIFESTS = {
    30: "compiled.json",
    31: "modules.json",
    32: "carry.json",
    33: "early.json",
    34: "frames.json",
    35: "pick.json",
    36: "unit.json",
    37: "directory.json",
    38: "tally.json",
    39: "page.json",
}
VERSIONS = tuple(MANIFESTS)


def controller(text):
    text = replace(
        text,
        "import {R20Proofs}",
        'import {NativeHistory} from "../state/NativeHistory.sol";\nimport {R20Proofs}',
    )
    text = replace(
        text,
        "FinalizedState internal accepted;",
        "FinalizedState internal accepted;\n    FinalizedState internal published;",
    )
    text = replace(text, "            29\n", "            30\n")
    text = replace(
        text,
        "uint32(29),accepted.blockRoot,",
        "uint32(30),accepted.blockRoot,published.blockRoot,",
    )
    text = replace(
        text,
        "return abi.encode(e,link.selected.state.nextRosterRoot);",
        "return abi.encode(e,link.selected.state.nextRosterRoot,link.selected.state);",
    )
    text = replace(
        text,
        "accepted = _record(start.state, start.root);",
        "accepted = _record(start.state, start.root);\n        published = accepted;",
    )
    text = portion(text, "    function latest()", "    function effectiveRule(", "")
    insert = (HERE / "Publish.sol.inc").read_text(encoding="utf-8")
    return portion(
        text,
        "    function advance(bytes calldata evidence)",
        "    function verify(bytes calldata evidence)",
        insert + "\n",
    )


def permit(text):
    text = replace(text, "e.verifierVersion != 29", "e.verifierVersion != 30")
    for a, b in (("latest", "frontier"), ("observation", "frontierReceipt")):
        text = replace(text, "function " + a + "(", "function " + b + "(")
        text = replace(text, "book." + a + "(", "book." + b + "(")
    return text


def input_files(template, n):
    pins = parse((HERE / "predecessor.json").read_bytes())
    files = pins["sources"]
    if n == 1024:
        files.update(pins["1024"])
    for name, expected in files.items():
        data = (template / "lab" / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == expected, "changed source " + name)
        yield name, data.decode()


def layout(out):
    def normalized(x):
        if isinstance(x, list):
            return [normalized(i) for i in x]
        if isinstance(x, dict):
            return {k: normalized(v) for k, v in x.items() if k != "contract"}
        return x

    def read(name):
        return normalized(previous.artifact(out, name, name)["storageLayout"])

    expected = read(NAME)
    for module in ("Registry", "Resume", "Route", "Tables", "Sign", "Window", "Checks"):
        check(read(module) == expected, "storage layout " + module)


def spec(work, n, version=30):
    check(version in VERSIONS, "unknown profile")
    out = work / "lab/work/foundry-out"
    layout(out)
    sizes = previous.fingerprint(out, (*MODULES, NAME))
    result = {
        "seats": n,
        "version": version,
        "sizes": sizes,
        "modules": keccak(
            b"".join(bytes.fromhex(sizes[k]["runtime"]) for k in MODULES)
        ).hex(),
        "bootstrap": previous.source.pins(n)["bootstrap"],
    }
    return result


def verify(work, n, version=30):
    raw = (work / "build.json").read_bytes()
    manifest = parse((HERE / MANIFESTS[version]).read_bytes())
    check(
        sha256(raw).hexdigest() == manifest[str(n)]
        and parse(raw) == spec(work, n, version),
        "different catch-up profile or bytecode",
    )
    return parse(raw)


def build_candidate(template, work, n, version):
    """Produce unqualified trial bytes for review before pinning a new version."""
    check(version in VERSIONS, "unknown candidate version")
    if version == 39:
        from research.r20_page_fold import transform as page
    if version >= 38:
        from research.r20_tally import transform as tally
    if version >= 37:
        from research.r20_directory import transform as directory
    if version >= 36:
        from research.r20_routine import budget
        from research.r20_unit import transform as unit
    if version >= 35:
        from research.r20_pick import transform as pick

    original = previous.verify(template, n)
    (budget if version >= 36 else previous).fresh(work, [template])
    lab = work / "lab"
    for name, text in input_files(template, n):
        if name == HOST:
            host = controller(text)
            if version >= 31:
                host = move(host)
            if version >= 32:
                host = stable(host)
            if version >= 33:
                host = early.flexible(host)
            if version >= 34:
                from research.r20_frames.compact import host as remaining

                host = remaining(host)
            if version >= 35:
                host = pick.host(host)
                host = replace(host, "            34\n", f"            {version}\n")
                host = replace(
                    host,
                    "uint32(34),accepted.blockRoot",
                    f"uint32({version}),accepted.blockRoot",
                )
            if version >= 37:
                host = directory.host(host)
            if version >= 38:
                host = tally.host(host)
            continue
        if version >= 36 and name == unit.EVIDENCE:
            text = unit.evidence(text)
            if version >= 37:
                text = directory.evidence(text)
        if version >= 35 and name == "test/r19/native/R20Roster.sol":
            text = pick.roster(text)
            if version >= 37:
                text = directory.roster(text)
            if version >= 38:
                text = tally.roster(text)
            if version == 39:
                text = page.roster(text)
        if name == PERMIT:
            text = permit(text)
            if version >= 31:
                text = replace(
                    text, "e.verifierVersion != 30", f"e.verifierVersion != {version}"
                )
            if version >= 33:
                text = early.permit(text)
        previous.wide.v25.put(lab, name, text)
    marker = "contract R20Medium is Format"
    check(host.count(marker) == 1, "controller")
    # Compile the complete unit twice for V36 onwards. Dropping the controller can
    # change inlining in the linked modules when the evidence code changes.
    first = host if version >= 36 else host.split(marker)[0]
    previous.wide.v25.put(lab, HOST, first)
    previous.compile_lab(lab)
    out = lab / "work/foundry-out"
    modules = previous.fingerprint(out, MODULES)
    key = keccak(b"".join(bytes.fromhex(modules[k]["runtime"]) for k in MODULES)).hex()
    check(key != original["modules"], "unchanged helpers")
    host = replace(host, original["modules"], key)
    if modules["R20Proofs"] != original["sizes"]["R20Proofs"]:
        host = replace(
            host,
            original["sizes"]["R20Proofs"]["runtime"],
            modules["R20Proofs"]["runtime"],
        )
    previous.wide.v25.put(lab, HOST, host)
    previous.compile_lab(lab)
    result = spec(work, n, version)
    check(
        result["modules"] == key
        and all(result["sizes"][k] == modules[k] for k in MODULES),
        "module drift",
    )
    data = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    with (work / "build.json").open("xb") as f:
        f.write(data)
    print(n, sha256(data).hexdigest(), result["sizes"][NAME], flush=True)
    if version >= 36:
        budget.space(work)
    else:
        previous.reserve(work)


def compile_lab(template, work, n, version=30):
    build_candidate(template, work, n, version)
    verify(work, n, version)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("template", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("seats", type=int, choices=(256, 1024))
    p.add_argument("--version", type=int, choices=VERSIONS, default=30)
    args = p.parse_args()
    compile_lab(args.template.resolve(), args.work.resolve(), args.seats, args.version)
