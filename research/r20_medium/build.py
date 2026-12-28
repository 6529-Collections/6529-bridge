"""Derive private V25 sources in a fresh directory. Existing V24 code stays untouched."""

import json
import shutil
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import ROOT, replace
from research.r20_compact.build import DIR, compact, original, proofs
from research.r20_native.build import NATIVE, Clock, external_body, forge, generate, put
from research.r20_native.turn import PIN as TURN
from research.r20_reuse import build as base
from research.r20_reuse.outbound import PIN as ACTION
from research.seats_prefix.source import ANCHOR

NAME = "R20Medium"
HERE = Path(__file__).resolve().parent
SIZES = {ANCHOR: (18, 18), ACTION: (20, 21), TURN: (20, 22)}


def calendar(pin):
    count, days = SIZES[pin]
    return Clock(20746, 300000, tuple((i + 1, i * 288) for i in range(count)), days)


def reserve(work):
    check(shutil.disk_usage(work).free > 19.75 * 2**30, "disk reserve")


def dependencies():
    for source, expected in json.loads((HERE / "sources.json").read_bytes()).items():
        data = (ROOT / source).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == expected, "changed input " + source)


def roster(source):
    # Keep every position in a stable account permutation. The lower word
    # covers positions 0..31 and the upper word covers 32..63.
    s = base.roster(source)
    s = replace(s, "MAX_KEYS = 32;", "MAX_KEYS = 64;")
    s = replace(s, "uint256 accountOrder;", "uint256[2] accountOrder;")
    s = replace(s, "returns (uint256 packed)", "returns (uint256[2] memory packed)")
    s = replace(
        s,
        "packed |= order[i] << (8 * i);",
        "packed[i >> 5] |= order[i] << (8 * (i & 31));",
    )
    s = replace(s, "uint256 order = rosterSlot ? d.accountOrder : 0;", "uint256 order;")
    return replace(
        s,
        "uint256 i = rosterSlot ? uint8(order >> (j * 8)) : j;",
        """if (rosterSlot && (j & 31) == 0) order = d.accountOrder[j >> 5];
            uint256 i = rosterSlot ? uint8(order >> ((j & 31) * 8)) : j;""",
    )


def wide_proofs(clock):
    s = proofs(clock)
    for old, new in (
        ("uint32 seen;", "uint64 seen;"),
        ("uint32[4] prior;", "uint64[4] prior;"),
        ("returns (uint32 bits,", "returns (uint64 bits,"),
        ("v.length > 12", "v.length > 16"),
        ("9..12 above limits size to 1..4", "9..16 above limits size to 1..8"),
        ("bits |= uint32(uint8", "bits |= uint64(uint8"),
    ):
        s = replace(s, old, new)
    return s


def permit(clock):
    s = replace(
        base.permit_for(clock), "e.verifierVersion != 24", "e.verifierVersion != 25"
    )
    if clock.days == 18:
        # The old 0c28 history is never a v2 table source.
        s = replace(
            s, "e.verifierVersion != 25", "e.rule != 20 || e.verifierVersion != 25"
        )
        s = replace(s, "rule != e.rule", "rule != 20 || rule != e.rule")
    return replace(s, "count > 32", "count > 64")


def medium(source, permit_pin, pin):
    s = base.pair(source, permit_pin)
    for old, new in (
        ("contract R20Pair is", "contract R20Medium is"),
        ("            24\n", "            25\n"),
        ("uint32 seen;", "uint64 seen;"),
        ("uint32 bits = b.prior[i];", "uint64 bits = b.prior[i];"),
        ("uint32 included =", "uint64 included ="),
        ("uint32 bit = uint32(1) << i;", "uint64 bit = uint64(1) << i;"),
        (
            "    function _list(",
            """    /// Any submitter may open a previously authorized native root.
    function install(uint32 day, R20Roster.Entry[] calldata entries) external {
        if (entries.length == 0) revert BadRoster();
        _list(day, entries);
    }

    function _list(""",
        ),
    ):
        s = replace(s, old, new)
    if pin == ANCHOR:
        # Keep the original calendar including the next epoch's retention
        # calculation, but accept only the last pre-activation old-side link.
        s = replace(s, "e.epoch <= old.epoch", "e.slot != 264 || e.epoch <= old.epoch")
    return s


def fingerprint(out):
    result = {}
    for name in ("R20Body", "R20Evidence", "R20Proofs", "PairPermit", NAME):
        item = base.artifact(out, name)
        code = [
            bytes.fromhex(item[k]["object"][2:])
            for k in ("bytecode", "deployedBytecode")
        ]
        sizes = [len(v) for v in code]
        check(sizes[0] < 46000 and sizes[1] <= 24576, "EVM size " + name + str(sizes))
        result[name] = {"sizes": sizes, "keccak": [keccak(x).hex() for x in code]}
    return result


def build(dest, pin):
    dest = Path(dest).resolve()
    reserve(dest.parent)
    dependencies()
    clock = calendar(pin)
    work = generate(dest, clock)
    for path in (Path("src/Outbox.sol"), Path("test/r19/state/NativeHistory.sol")):
        put(work, path, original(path))
    put(work, DIR / "R20Proofs.sol", wide_proofs(clock))
    put(work, base.HELPER, permit(clock))
    path = NATIVE / "R20Roster.sol"
    put(work, path, roster((work / path).read_text()))
    external_body(work, pin)
    forge(work, "build", (DIR / "R20Proofs.sol").as_posix(), base.HELPER.as_posix())
    out = work / "work/foundry-out"
    native = (work / NATIVE / "R20Relay.sol").read_text()
    code = compact(clock, pin, base.codehash(out, "R20Proofs"), native)
    put(
        work, DIR / (NAME + ".sol"), medium(code, base.codehash(out, "PairPermit"), pin)
    )
    reserve(work)
    forge(work, "build", (DIR / (NAME + ".sol")).as_posix())
    hashes = fingerprint(out)
    print("built", pin.hex(), hashes[NAME]["sizes"], flush=True)
    return out
