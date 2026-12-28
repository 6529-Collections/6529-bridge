"""Derive the roster page variant in the same fresh, external build tree."""

import json
from pathlib import Path

from reader.codec import check
from research.long_link.build import replace
from research.short_prefix.build import build as direct, hashes
from research.thousand_prefix.build import BOOK, NATIVE, WINDOW, compile_only

from .derive import derive

HERE = Path(__file__).resolve().parent


def verify_build(out, seats):
    check(hashes(out) == json.loads((HERE / f"build-{seats}.json").read_bytes()), "different reweight bytecode")


def _compile(work, seats):
    work = Path(work).resolve()
    out = direct(work, seats)
    before = hashes(out)
    path = work / BOOK
    path.write_bytes(derive(path.read_text()).encode())
    compile_only(work, BOOK)
    old = before["SeatBook"]["keccak"][0]
    new = hashes(out)["SeatBook"]["keccak"][0]
    check(new != old, "unchanged roster helper")
    relay = work / NATIVE
    relay.write_bytes(replace(relay.read_text(), old, new).encode())
    compile_only(work, WINDOW)
    after = hashes(out)
    check(after["SeatBook"]["keccak"][0] == new and after["BlsWindow"] != before["BlsWindow"]
          and all(after[k] == before[k] for k in ("NativeEvidence", "NativeBody", "ShortProofs")),
          "different signed path")
    return out


def build(work, seats=1000):
    out = _compile(work, seats)
    verify_build(out, seats)
    return out
