"""Compare isolated UnitRoster draw implementations using the same native data and local Lab."""

from hashlib import sha256
from pathlib import Path
import subprocess


ORIGINAL = "5408ec155e89b165ec20bc74bdd8d1d3f4fb8798af4aa5ecc4fd91b9d1a47045"
SOURCE = Path(__file__).resolve().parents[2] / "test/r19/scale/UnitRoster.sol"


def replace(src, old, new):
    if src.count(old) != 1:
        raise ValueError("Unexpected source segment " + old[:45])
    return src.replace(old, new)


def code_cache(src):
    """Only change storage of the final duty hashes. The 80 words retain their offsets."""
    src = replace(src, """    mapping(bytes32 => bytes32[80]) private draws;
    mapping(bytes32 => bool) private ready;""", """    mapping(bytes32 => address) private draws;""")
    src = replace(src, "return ready[_seed(epoch, seedMix)];", "return draws[_seed(epoch, seedMix)] != address(0);")
    src = replace(src, "if (ready[seed]) return;", "if (draws[seed] != address(0)) return;")
    src = replace(src, "bytes32[80] storage cache = draws[seed];", "bytes memory cache = new bytes(1 + 80*32);")
    src = replace(src, "cache[k] = hash;", 'assembly ("memory-safe") { mstore(add(add(cache, 33), shl(5,k)),hash) }')
    src = replace(src, "cache[++k] = hash;", '++k; assembly ("memory-safe") { mstore(add(add(cache, 33), shl(5,k)),hash) }')
    src = replace(src, "ready[seed] = true;", """address page = address(new UnitPage(cache));
        if (page.code.length != cache.length || page.codehash != keccak256(cache)) revert BadPage();
        draws[seed] = page;""")
    src = replace(src, "|| !ready[seed])", "|| draws[seed] == address(0))")
    return replace(src, "return draws[seed][j * 10 + (positions ? 0 : 1 + offset / SLICE)];",
                   """address page = draws[seed];
        uint256 pos = 1 + 32*(j * 10 + (positions ? 0 : 1 + offset / SLICE));
        bytes32 answer;
        assembly ("memory-safe") {
            extcodecopy(page, 0, pos, 32)
            answer := mload(0)
        }
        return answer;""")


def paired(src, stored):
    """Permutation on [uint16be position | identifier] with no supplied position data."""
    if stored:
        src = replace(src, "1 + 32 * (index % PAGE)", "3 + 34 * (index % PAGE)")
        src = replace(src, "1 + 32 * count", "1 + 34 * count")
        src = replace(src, "mstore(add(add(data, 33), shl(5, i)), id)",
                      """let dest := add(add(data, 33), mul(34, i))
                mstore(dest, shl(240, add(offset, i)))
                mstore(add(dest, 2), id)""")
    src = replace(src, "returns (bytes32[] memory ids) {\n        ids = new bytes32[](size);",
                  "returns (bytes memory ids) {\n        ids = new bytes(34 * uint256(size));")
    src = src.replace("i < ids.length", "i < size").replace("ids.length - i", "size - i")
    if stored:
        src = replace(src, "add(add(ids, 32), shl(5, i)), 1, shl(5, count)",
                      "add(add(ids, 32), mul(34, i)), 1, mul(34, count)")
    src = replace(src, "bytes32[] memory ids, bytes32[] memory order", "uint256 n, bytes memory order")
    src = replace(src, """            let n := mload(ids)
            let start := add(order, 32)
            for { let i := 0 } lt(i, n) { i := add(i, 1) } {
                mstore(add(start, shl(5, i)), i)
            }""", """            let start := add(order, 32)""" + ("" if stored else """
            for { let i := n } gt(i, 0) {} {
                i := sub(i, 1)
                let dest := add(start, mul(34, i))
                let id := mload(add(start, shl(5,i)))
                mstore(dest, shl(240, i))
                mstore(add(dest,2), id)
            }"""))
    src = replace(src, "shl(5, mod(shr(192, pool), remaining))", "mul(34, mod(shr(192, pool), remaining))")
    src = replace(src, """let a := add(start, shl(5, remaining))
                let tmp := mload(a)
                mstore(a, mload(b))
                mstore(b, tmp)""", """let a := add(start, mul(34, remaining))
                let tmp := mload(a)
                let tail := mload(add(a, 2))
                mstore(a, mload(b))
                mstore(add(a, 2), mload(add(b, 2)))
                mstore(b, tmp)
                mstore(add(b, 2), tail)""")
    src = replace(src, """let pos := add(start, shl(5, i))
                let index := mload(pos)
                mstore(add(add(packed, 32), shl(1, i)), shl(240, index))
                mstore(pos, mload(add(add(ids, 32), shl(5, index))))""", """let pos := add(start, mul(34, i))
                mstore(add(add(packed, 32), shl(1, i)), mload(pos))
                mstore(add(start, shl(5,i)), mload(add(pos, 2)))""")
    src = replace(src, "bytes32[] memory order = new bytes32[](n);", "bytes memory order = _copy();")
    return replace(src, "_shuffle(seed, _copy(), order, packed);", "_shuffle(seed, n, order, packed);")


def unroll(src):
    """Consume the four native uint64 draws in order, with a scalar remainder."""
    start = src.index("            let pool := 0")
    stop = src.index("            for { let i := 0 } lt(i, n)", start)
    one = """
                {
                    let b := add(start, mul(34, mod(shr(192, pool), remaining)))
                    pool := shl(64, pool)
                    remaining := sub(remaining, 1)
                    let a := add(start, mul(34, remaining))
                    let tmp := mload(a)
                    let tail := mload(add(a, 2))
                    mstore(a, mload(b))
                    mstore(add(a, 2), mload(add(b, 2)))
                    mstore(b, tmp)
                    mstore(add(b, 2), tail)
                }"""
    return src[:start] + """            let remaining := n
            for { } gt(remaining, 4) { } {
                mstore(add(input, 64), shr(2, sub(n, remaining)))
                let pool := keccak256(input, 96)""" + one * 4 + """
            }
            if gt(remaining, 1) {
                mstore(add(input, 64), shr(2, sub(n, remaining)))
                let pool := keccak256(input, 96)
                for { } gt(remaining, 1) { } {""" + one + """
                }
            }
""" + src[stop:]


def sized(src):
    """Derive width from the immutable roster size and native duty endpoints."""
    src = replace(src, "uint32 public immutable size;", """uint32 public immutable size;
    uint256 private immutable stride;""")
    src = replace(src, "size = n_;", """size = n_;
        stride = 1 + (uint256(n_)+1599)/1600;""")
    src = replace(src, "new bytes(1 + 80*32)", "new bytes(1 + 8*stride*32)")
    if src.count("j * 10") != 2:
        raise ValueError("Unexpected duty stride")
    return src.replace("j * 10", "j * stride")


def build(root, variant):
    src = SOURCE.read_text(encoding="utf-8")
    if sha256(src.encode()).hexdigest() != ORIGINAL:
        raise ValueError("Different baseline")
    if variant != "original":
        src = code_cache(src)
    if variant in ("paired", "stored", "unrolled", "sized"):
        src = paired(src, variant != "paired")
    if variant in ("unrolled", "sized"):
        src = unroll(src)
    if variant == "sized":
        src = sized(src)
    folder = root.resolve() / variant
    path = folder/"src/UnitRoster.sol"
    path.parent.mkdir(parents=True)
    path.write_text(src, encoding="utf-8", newline="\n")
    path.with_name("DrawReads.sol").write_bytes(Path(__file__).with_name("DrawReads.sol").read_bytes())
    (folder/"foundry.toml").write_text("""[profile.default]
src = "src"
test = "test"
libs = []
solc_version = "0.8.37"
evm_version = "prague"
optimizer = true
optimizer_runs = 200
via_ir = true
bytecode_hash = "none"
chain_id = 31337
""")
    cmd = ["forge", "build", "--offline", "-j", "2", "--root", str(folder)]
    with (folder/"compile.log").open("xb") as log:
        subprocess.run(cmd, cwd=folder, check=True, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
    return folder/"out"
