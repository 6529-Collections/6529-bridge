"""Generate an isolated V26 with V25's exact link ABI and observation layout."""

from hashlib import sha256
from pathlib import Path

from reader.codec import check, parse
from research.long_link.build import replace
from research.r20_medium import build as v25
from research.r20_turn64.build import CLOCK, pins
from research.r20_turn64.build import dependencies as baseline_inputs

HERE = Path(__file__).resolve().parent


def dependencies():
    baseline_inputs()
    for key, digest in parse((HERE / "inputs.json").read_bytes()).items():
        data = (v25.ROOT / key).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == digest, "source drift " + key)


def portion(s, a, b, new):
    check(s.count(a) == s.count(b) == 1, "unknown template")
    i, j = s.index(a), s.index(b)
    check(i < j, "different template order")
    return s[:i] + new + s[j:]


def shuffle(s):
    # The voter list and both epoch seeds are fixed across the suffix.
    s = replace(
        s,
        "uint64 slot, bytes32 seedMix)",
        "uint64 slot, bytes32 seedMix, uint32[] memory perm)",
    )
    s = replace(
        s,
        "returns (uint32[] memory indices)",
        "returns (uint32[] memory indices, uint32[] memory)",
    )
    s = replace(s, "return new uint32[](0);", "return (new uint32[](0),perm);")
    s = replace(s, "return indices;", "return (indices,perm);")
    s = replace(
        s,
        "        bytes32 seed =",
        "        if (perm.length == 0) {\n        bytes32 seed =",
    )
    s = replace(s, "uint32[] memory perm = new", "perm = new")
    s = replace(
        s,
        "        for (uint256 i = start;",
        "        }\n        for (uint256 i = start;",
    )
    return replace(
        s,
        "            indices[i - start] = perm[i];\n        }",
        "            indices[i - start] = perm[i];\n        }\n        return (indices,perm);",
    )


def roster(s, cached=True):
    if cached:
        s = shuffle(s)
    # Both old and new IDs are strictly increasing, as checked by install.
    # The old bitmap references its own immutable key list, never today's positions.
    s = portion(
        s,
        "    // Participation follows",
        "    function pick(",
        """    function translate(Day storage prior, Day storage current, uint256 bits) internal view returns (uint256 result) {
        uint256 i;
        uint256 j;
        while (i < prior.ids.length && j < current.ids.length) {
            bytes32 a = prior.ids[i];
            bytes32 b = current.ids[j];
            if (a == b && ((bits >> i) & 1) != 0) result |= 1 << j;
            if (a <= b) ++i;
            if (b <= a) ++j;
        }
    }

""",
    )
    s = replace(
        s,
        "mapping(uint64 => mapping(bytes32 => bool)) storage seen,",
        "uint256 mask, uint64 weight,",
    )
    return portion(
        s,
        "        uint256 mask;",
        "        bool rosterSlot =",
        """        if (version < 3 || epoch < 7 || epoch - 7 < oldestEpoch) {
            mask = 0;
            weight = 0;
        }
""",
    )


def fast(s, cached=True):
    s = replace(s, "            25\n", "            26\n")
    s = replace(
        s,
        "        uint64 endorsedEpoch;",
        """        uint64 endorsedEpoch;
        uint256 eligible;
        uint64 eligibleWeight;""",
    )
    s = replace(
        s, "    mapping(uint64 => mapping(bytes32 => bool)) private seen;\n", ""
    )
    if cached:
        s = replace(
            s,
            "        uint64 endorsedEpoch;",
            """        uint64 endorsedEpoch;
        uint32[] previousOrder;
        uint32[] currentOrder;""",
        )
        s = replace(
            s,
            "uint32[] memory indices = d.committee(network, v, previous ? w.base.previousSeed : w.base.seed);",
            """(uint32[] memory indices,uint32[] memory ordered) = d.committee(
            network, v, previous ? w.base.previousSeed : w.base.seed,
            previous ? w.previousOrder : w.currentOrder
        );
        if (previous) w.previousOrder = ordered;
        else w.currentOrder = ordered;""",
        )
    s = replace(s, "            seen,", "            w.eligible, w.eligibleWeight,")
    s = replace(s, "_installWindow(w.endorsedEpoch, w.base);", "_installWindow(w, d);")
    s = replace(
        s,
        "function _installWindow(uint64 epoch, R20Proofs.Base memory b) internal virtual {",
        """function _installWindow(Work memory w, R20Roster.Day storage today) private {
        uint64 epoch = w.endorsedEpoch;
        R20Proofs.Base memory b = w.base;
        uint32 currentDay = _day(epoch * 8);
        uint256 current;
        uint256 prior;""",
    )
    s = replace(
        s,
        "                continue;\n            }\n            observed[e] = tag;",
        "            } else observed[e] = tag;",
    )
    return portion(
        s,
        """            for (uint256 j; j < d.weights.length; ++j) {
                if ((bits >> j) & 1 == 1) seen""",
        "    function _vote(",
        """            // At 36 epochs/day this four-epoch range uses at most two adjacent days.
            if (_day(e * 8) == currentDay) current |= bits;
            else prior |= bits;
        }
        if (prior != 0) {
            current |= _source(rosters[currentDay - 1]).translate(_source(today), prior);
        }
        w.eligible = current;
        for (uint256 i; i < today.weights.length; ++i) {
            if ((current >> i) & 1 == 1) w.eligibleWeight += today.weights[i];
        }
    }

""",
    )


def build(dest, pin, *, cached=True):
    dependencies()
    check(pin in (v25.TURN, bytes.fromhex(pins()["bootstrap"])), "unrecognized lab")
    v25.reserve(dest.parent)
    work = v25.generate(dest, CLOCK)
    for path in (Path("src/Outbox.sol"), Path("test/r19/state/NativeHistory.sol")):
        v25.put(work, path, v25.original(path))
    path = v25.NATIVE / "R20Roster.sol"
    v25.put(work, path, roster(v25.roster((work / path).read_text()), cached))
    proofs = v25.DIR / "R20Proofs.sol"
    helper = v25.base.HELPER
    v25.put(work, proofs, v25.wide_proofs(CLOCK))
    v25.put(
        work,
        helper,
        replace(
            v25.permit(CLOCK), "e.verifierVersion != 25", "e.verifierVersion != 26"
        ),
    )
    v25.external_body(work, pin)
    v25.forge(work, "build", proofs.as_posix(), helper.as_posix())
    out = work / "work/foundry-out"
    native = (work / v25.NATIVE / "R20Relay.sol").read_text()
    code = v25.compact(CLOCK, pin, v25.base.codehash(out, "R20Proofs"), native)
    path = v25.DIR / (v25.NAME + ".sol")
    s = v25.medium(code, v25.base.codehash(out, "PairPermit"), pin)
    v25.put(work, path, fast(s, cached))
    v25.reserve(work)
    v25.forge(work, "build", path.as_posix())
    print("compiled", v25.fingerprint(out)[v25.NAME], flush=True)
    return out
