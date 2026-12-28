"""Reproduce the isolated direct link in an external workspace."""

import json
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import ROOT, replace
from research.long_slim.build import cut
from research.thousand_prefix.build import (
    BOOK, EVIDENCE, HERE as ORIGINAL, NATIVE, WINDOW, bytecodes, compile_only,
    evidence, fingerprint, relay, window,
)

from research.many_prefix.build import HERE as MANY, aggregate, book, native, repeat

from .wide import batch, methods, proof_source

HERE = Path(__file__).resolve().parent
PROOFS = "research/short_prefix/ShortProofs.sol"
MORE = {
    "test/r19/state/NativeHistory.sol": "c0392d6c1ae4f7c3de16e38714a08b763cc91bd6dfdf2ee414d815afaf6f0e06",
    "test/r19/state/IStateBridge.sol": "e951ff0a4c5fc64d1cd66e83eb3123304f623774af81797bac498e8a972ebb3c",
    "research/thousand_prefix/build.py": "ac33d2ab59996043a2e4b6c3ade59a78fa94f0e2992f39d17d175306e5301179",
}


def hashes(out):
    f = fingerprint(out)
    pair = bytecodes(out, "ShortProofs")
    f["ShortProofs"] = dict(size=[len(v) for v in pair], keccak=[keccak(v).hex() for v in pair])
    return f


def verify_build(out, seats=1000):
    name = "build.json" if seats == 1000 else f"build-{seats}.json"
    check(hashes(out) == json.loads((HERE / name).read_bytes()), "different short link bytecodes")


def _compile(work, seats=1000):
    batch(seats)
    work = Path(work).resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "choose an empty new external directory")
    work.mkdir()
    sources = json.loads((ORIGINAL / "sources.json").read_bytes()) | MORE
    for name, digest in sources.items():
        data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == digest, "different source " + name)
        if name.endswith(".py"):
            continue
        path = work / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    path = work / PROOFS
    path.parent.mkdir()
    helper = (ROOT / PROOFS).read_text()
    path.write_bytes((helper if seats == 1000 else proof_source(helper, seats)).encode())
    compile_only(work, PROOFS)
    out = work / "work/foundry-out"
    proof_hash = keccak(bytecodes(out, "ShortProofs")[0]).hex()
    template = (HERE / "WindowMethods.sol.in").read_text()
    if seats == 1000:
        base = json.loads((ORIGINAL / "build.json").read_bytes())
        source = relay((work / NATIVE).read_text(), base["SeatBook"]["keccak"][0])
    else:
        template = methods(template, seats)
        base = json.loads((MANY / f"build-{seats}.json").read_bytes())
        (work / BOOK).write_bytes(book((work / BOOK).read_text(), seats).encode())
        source = native((work / NATIVE).read_text(), seats, base["SeatBook"]["keccak"][0])
    source = replace(source, "import {SeatBook}",
                     'import {ShortProofs} from "../../../research/short_prefix/ShortProofs.sol";\nimport {SeatBook}')
    source = source[:source.index("    function _seed(")] + replace(template, "0xHASH", "0x" + proof_hash)
    (work / NATIVE).write_bytes(source.encode())
    code = window((work / WINDOW).read_text())
    code = cut(code, "    /// The BLS proposal path", "    function _ready()", "")
    if seats != 1000:
        code = repeat(code, "1000", str(seats), 2)
    (work / WINDOW).write_bytes(code.encode())
    ev = (work / EVIDENCE).read_text()
    (work / EVIDENCE).write_bytes((evidence(ev) if seats == 1000 else aggregate(ev, seats)).encode())
    compile_only(work, WINDOW)
    all_code = hashes(out)
    check(all(all_code[name] == base[name] for name in ("SeatBook", "NativeEvidence", "NativeBody")),
          "changed old BLS or roster verifier")
    check(proof_hash == all_code["ShortProofs"]["keccak"][0], "different proof helper")
    return out


def build(work, seats=1000):
    out = _compile(work, seats)
    verify_build(out, seats)
    return out
