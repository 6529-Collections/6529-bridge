"""Narrow derivation of the local, weighted old BLS replay for two fixed draws."""

import json
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import ROOT, replace
from research.thousand_prefix.build import (
    BOOK, EVIDENCE, HERE as TRIAL_05, NATIVE, WINDOW, bytecodes, compile_only, evidence,
    fingerprint, relay, window,
)

HERE = Path(__file__).resolve().parent
DERIVER = "ac33d2ab59996043a2e4b6c3ade59a78fa94f0e2992f39d17d175306e5301179"


def groups(size):
    """Native EpochDraw with 8 slots, cap 200, max 16 groups per slot."""
    check(type(size) is int and size in (2000, 4096), "unsupported electorate")
    k = min(16, max(1, (size + 1599) // 1600))
    return tuple(size * (c + 1) // (8 * k) - size * c // (8 * k) for c in range(k))


def repeat(source, old, new, n):
    check(source.count(old) == n, "different source " + old)
    return source.replace(old, new)


def book(source, size):
    slots = (size + 127) // 128
    depth = (slots - 1).bit_length()
    check(slots == 1 << depth, "page branch requires a full page tree")
    source = replace(source, "Local Trial 05.", "Local multi-committee trial.")
    source = replace(source, "the three existing siblings", "the existing siblings")
    source = replace(source, "104 entries. No lookup is available until all eight",
                     f"{size - 128 * (slots - 1)} entries. No lookup is available until all {slots}")
    source = replace(source, "N = 1000;", f"N = {size};")
    source = replace(source, "address[8] pages;", f"address[{slots}] pages;")
    source = replace(source, "uint64[8] sums;", f"uint64[{slots}] sums;")
    source = replace(source, "proof.length != 136", f"proof.length != {16 + depth * 40}")
    source = repeat(source, "j < 8;", f"j < {slots};", 2)
    source = repeat(source, "j == 7 ? 104 : PAGE",
                    f"j == {slots - 1} ? {size - 128 * (slots - 1)} : PAGE", 2)
    # The contiguous slot slice equals the concatenation of its native
    # committees. The inner floor boundaries telescope exactly.
    source = replace(source, "There is one committee of 125", "Flatten the committees into 125")
    source = repeat(source, "125", str(size // 8), 5)
    return repeat(source, "4000", str(32 * (size // 8)), 2)


def aggregate(source, size):
    source = evidence(source)
    source = replace(source, "All supported rosters have one committee per slot.",
                     "The fixture covers every committee in one aggregate.")
    source = replace(source, "uint256 n = 125;", f"uint256 n = {size // 8};")
    mask = (1 << len(groups(size))) - 1
    source = replace(source, "uint16(bytes2(v[152:])) != 1", f"uint16(bytes2(v[152:])) != {mask}")
    source = replace(source, "if (count == 0) continue;", "if (count != 1) revert BadVote();")
    source = replace(source, "uint256 participants;", "uint256[2] participants;")
    source = replace(source, "vote.participants |= uint256(1) << i;",
                     "vote.participants[i / 256] |= uint256(1) << (i % 256);")
    return replace(source, "if (vote.participants == 0)", "if (used != n * 160)")


def native(source, size, creation):
    source = relay(source, creation)
    source = repeat(source, "1000", str(size), 3)
    source = repeat(source, "uint256[4]", f"uint256[{(size + 255) // 256}]", 3)
    return replace(source, "vote.participants >> i", "vote.participants[i / 256] >> (i % 256)")


def verify_build(out, size):
    groups(size)
    check(fingerprint(out) == json.loads((HERE / f"build-{size}.json").read_bytes()),
          "different old prefix artifacts")


def _compile(work, size):
    groups(size)
    work = Path(work).resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "choose a new external directory")
    check(sha256((TRIAL_05 / "build.py").read_bytes().replace(b"\r\n", b"\n")).hexdigest() == DERIVER,
          "different base derivation")
    work.mkdir()
    for name, expected in json.loads((TRIAL_05 / "sources.json").read_bytes()).items():
        data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == expected, "different input " + name)
        path = work / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(book(data.decode(), size).encode() if name == BOOK else data)
    out = work / "work/foundry-out"
    compile_only(work, BOOK)
    creation = keccak(bytecodes(out, "SeatBook")[0]).hex()
    changes = {WINDOW: lambda s: repeat(window(s), "1000", str(size), 2),
               EVIDENCE: lambda s: aggregate(s, size), NATIVE: lambda s: native(s, size, creation)}
    for name, change in changes.items():
        path = work / name
        path.write_bytes(change(path.read_text()).encode())
    compile_only(work, WINDOW)
    check(keccak(bytecodes(out, "SeatBook")[0]).hex() == creation, "different book initcode")
    return out


def build(work, size):
    out = _compile(work, size)
    verify_build(out, size)
    return out
