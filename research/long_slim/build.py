"""Derive a list-by-value verifier from a fresh finite marker build."""
import json
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link import build as marker

ROSTER = "test/r19/native/NativeRoster.sol"


def cut(source, opening, closing, replacement):
    check(source.count(opening) == 1 and source.count(closing) == 1, "unexpected source")
    start, end = source.index(opening), source.index(closing)
    check(start < end, "out-of-order patch")
    return source[:start] + replacement + source[end:]


def roster(text):
    # Keep the entire native validation path, including point checks
    # and top-level day/length/weight binding. Use aligned memory arrays.
    change = marker.replace
    text = text.replace("Day storage", "Day memory")
    text = change(text, "        mapping(bytes32 => bytes) keys;", "        bytes[] keys;")
    text = change(text, "    /// Open the supplied root once,", "    /// Reopen the supplied root on every call,")
    text = change(text, "        bytes32[] memory hashes", """        d.weights = new uint64[](n);
        d.accounts = new bytes32[](n);
        d.ids = new bytes32[](n);
        d.active = new bool[](n);
        d.first = new bool[](n);
        d.keys = new bytes[](n);
        bytes32[] memory hashes""")
    for name, value in (("weights", "weight"), ("accounts", "account"), ("active", "active"),
                        ("first", "first"), ("ids", "keyId")):
        text = change(text, f"d.{name}.push(e.{value});", f"d.{name}[i] = e.{value};")
    text = change(text, "d.keys[e.keyId] =", "d.keys[i] =")
    text = cut(text, "    // Participation follows", "    function pick(", """    function key(Day memory d, bytes32 id) internal pure returns (bytes memory) {
        for (uint256 i; i < d.ids.length; ++i) if (d.ids[i] == id) return d.keys[i];
        revert WrongProposer();
    }

""")
    text = change(text, "mapping(uint64 => mapping(bytes32 => bool)) storage seen,", "uint256 eligible,")
    text = change(text, "(mask, weight) = window(d, epoch, seen);", """{
            mask = eligible;
            for (uint256 i; i < d.ids.length; ++i) {
                if ((mask & (1 << i)) != 0) weight += d.weights[i];
            }
        }""")
    return text


def verifier(text):
    change = marker.replace
    text = text.replace("NativeRoster.Day storage", "NativeRoster.Day memory")
    text = cut(text, "    mapping(uint32 => NativeRoster.Day) internal rosters;", "    mapping(uint64 => bytes32) private observed;", """    struct History {
        bytes32 root;
        bytes32[] ids;
    }
    mapping(uint32 => History) internal rosters;
""")
    text = cut(text, "        d = rosters[day];", "    function _installWindow(", """        bytes32 trusted = _direct[day];
        History storage record = rosters[day];
        if (trusted == 0 || (record.root != 0 && record.root != trusted)) revert BadRoster();
        d.install(day, trusted, supplied);
        if (record.root == 0) {
            record.root = trusted;
            record.ids = d.ids;
        }
    }

""")
    text = change(text, "NativeRoster.Day memory d = rosters[_day(e * 8)];", "History storage d = rosters[_day(e * 8)];")
    text = cut(text, "            for (uint256 j; j < d.ids.length; ++j)", "    function _vote(", """        }
    }

    /// The two four-epoch windows ending at T-4 and T-3 use all five
    /// authenticated words. Size and bits were checked against every
    /// historical observation, including after a shorter publication.
    function _eligible(Work memory w, uint64 slot, NativeRoster.Day memory actors)
        private view returns (uint256 mask)
    {
        uint64 epoch = slot / 8;
        if (epoch < 72 || epoch - 7 < w.base.ffg.oldestEpoch) return 0;
        uint32 day = _day(slot);
        uint256 oldMask;
        for (uint64 i; i < 4; ++i) {
            uint32 bits = w.base.prior[epoch - w.endorsedEpoch + i];
            if (_day((epoch - 7 + i) * 8) < day) oldMask |= bits;
            else mask |= bits;
        }
        // A four-epoch interval spans at most one day boundary. Use
        // historical key IDs and today's weight and account order.
        if (oldMask == 0) return mask;
        bytes32[] storage old = rosters[day - 1].ids;
        uint256 j;
        for (uint256 i; i < old.length && j < actors.ids.length; ++i) {
            if ((oldMask & (1 << i)) == 0) continue;
            bytes32 id = old[i];
            while (j < actors.ids.length && actors.ids[j] < id) ++j;
            if (j < actors.ids.length && actors.ids[j] == id) mask |= 1 << j;
        }
    }

""")
    text = change(text, "d.keys[d.ids[indices[j]]]", "d.keys[indices[j]]")
    text = change(text, "NativeRoster.Day memory voters)", "NativeRoster.Day memory voters, NativeRoster.Day memory actors)")
    text = change(text, "        NativeRoster.Day memory actors = rosters[_day(next)];\n", "")
    text = change(text, "            seen,", "            _eligible(w, next, actors),")
    text = change(text, "actors.keys[id]", "actors.key(id)")
    text = change(text, "_signed(w, link.suffix[0], w.endorsedEpoch * 8, d);", "_signed(w, link.suffix[0], w.endorsedEpoch * 8, d, d);")
    text = change(text, "            if (last) {", "            NativeRoster.Day memory actors = d;\n            if (last) {")
    text = change(text, "if (_day(next) != day) _list(day + 1, link.successor);", "if (_day(next) != day) actors = _list(day + 1, link.successor);")
    return change(text, "_signed(w, f, next, d);", "_signed(w, f, next, d, actors);")


def build(reference, target, pins):
    target.mkdir(exist_ok=False)
    for path in json.loads((marker.HERE / "sources.json").read_bytes()):
        data = (reference / path).read_bytes()
        if path == marker.BASE:
            data = verifier(data.decode()).encode()
        elif path == ROSTER:
            data = roster(data.decode()).encode()
        dst = target / path
        dst.parent.mkdir(exist_ok=True, parents=True)
        dst.write_bytes(data)
    verify_sources(target, pins)
    subprocess.run(["forge", "build", "--offline", "-j", "2", "--root", str(target)],
                   cwd=target, stdin=subprocess.DEVNULL, check=True)
    return target / "work/foundry-out"

def verify_sources(directory, pins):
    manifest = {
        path: sha256((directory / path).read_bytes()).hexdigest()
        for path in json.loads((marker.HERE / "sources.json").read_bytes())
    }
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    check(digest == pins["sources"], "derived source changed")


def verify_artifacts(out, pins):
    for label, expected in pins["contracts"].items():
        data = json.loads((out / (label + ".sol") / (label + ".json")).read_bytes())
        actual = [
            keccak(bytes.fromhex(data[key]["object"].removeprefix("0x"))).hex()
            for key in ("bytecode", "deployedBytecode")
        ]
        check(actual == expected, "compiler output changed at " + label)


def pair(work):
    pins = json.loads(Path(__file__).with_name("build.json").read_bytes())
    original = work / "marker"
    out = marker.build(original, "marker")
    verify_sources(original, pins["marker"])
    verify_artifacts(out, pins["marker"])
    out = build(original, work / "slim", pins["slim"])
    verify_artifacts(out, pins["slim"])
