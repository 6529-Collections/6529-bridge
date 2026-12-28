"""Generate the two bounded SHV2 readers in fresh, isolated work trees."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path

from reader.codec import check
from research.long_link.build import ROOT, replace

HERE = Path(__file__).resolve().parent
SIZES = {2000: (10, 46), 4096: (11, 39)}
LINK = "research/many_link/ManyLink.sol"
SELECTORS = {"begin": "ab1a4651", "openFrame": "c4335e87", "votes": "390433a5",
             "advance": "8227531f", "progress": "7aebd2a8"}


def _link(source, n):
    version, cap = SIZES[n]
    # ThousandDuties is used only as the ABI type for the independently
    # pinned deployment of the larger role verifier.
    source = source.replace("ThousandLink", "ManyLink").replace("ThousandOpenings", "ManyOpenings")
    source = replace(source, "Local registered trial 05 only", f"Local registered {n}-seat trial only")
    source = replace(source, "bytes32 expected = keccak256(", """(bytes32 openedRoot, uint256 seats,,,) = window.roster(20747);
        bytes32 expected = keccak256(""")
    source = replace(source, "window.ids(20747).length != 1000",
                     f"seats != {n} || openedRoot == 0 || openedRoot != d.roster()")
    source = replace(source, "d.opened() != 10", f"d.opened() != {(n + 99) // 100}")
    source = replace(source, "f.txHistoryAcc,\n            8", f"f.txHistoryAcc,\n            {version}")
    return replace(source, "signatures.length > 48", f"signatures.length > {cap}")


def _codec(source, n):
    # N is divisible by 8. In these rehearsals both the bitmap length
    # in bytes and the number of duties per occupied slot are N / 8.
    width = n // 8
    source = replace(source, "Trial 05 uses", "This trial uses")
    source = replace(source, "index >= 1000", f"index >= {n}")
    source = replace(source, "124 or 125", f"{width - 1} or {width}")
    source = replace(source, "311 ? 124 : 125", f"311 ? {width - 1} : {width}")
    source = replace(source, "new bytes(125)", f"new bytes({width})")
    return replace(source, "152 + 2 + 125", f"152 + 2 + {width}")


def _openings(source, n):
    width = n // 8
    source = replace(source, "contract ThousandOpenings", "contract ManyOpenings")
    source = replace(source, "/// The link supplies", """interface ActiveSeats {
    function activeWeights(uint32 day) external view returns (bytes memory);
}

/// The link supplies""")
    source = replace(source, "v.length != 133", f"v.length != {width + 8}")
    source = replace(source, "0x0c1900010000007d", f"0x0c190001{width:08x}")
    source = replace(source, "875 distinct votes and this frame adds 124",
                     f"{n - width} distinct votes and this frame adds {width - 1}")
    source = replace(source, "last.length != 125", f"last.length != {width}")
    source = source.replace("i < 125;", f"i < {width};").replace("new bytes(125)", f"new bytes({width})")
    source = replace(source, "    function _mask(", f"""    // Each native active weight is an unsigned, big-endian u64.
    // The pinned old window derives the table from its verified roster.
    function _weights(BlsWindow prefix) private view returns (bytes memory table) {{
        table = ActiveSeats(address(prefix)).activeWeights(20747);
        if (table.length != {8 * n}) revert BadOpening();
    }}

    function _weight(bytes memory table, uint32 index) private pure returns (uint64 value) {{
        if (index >= {n}) revert BadOpening();
        // The load ends at the requested entry and stays in the bytes
        // allocation, including for the first and the last seat.
        assembly ("memory-safe") {{
            value := and(mload(add(add(table, 8), mul(index, 8))), 0xffffffffffffffff)
        }}
    }}

    function _mask(""")
    source = replace(source, "uint64 weight = p.ffg.previousWeight;",
                     "bytes memory table = _weights(prefix);\n        uint64 weight = p.ffg.previousWeight;")
    source = replace(source, "head = Codec.root(f, c);",
                     "head = Codec.root(f, c);\n        bytes memory table = _weights(prefix);")
    return source.replace("prefix.activeWeight(20747, ", "_weight(table, ")


def generate(work, size):
    """Freeze only the 05 sources used by the targeted verifier build."""
    work = Path(work).resolve()
    check(size in SIZES and not work.exists() and not work.is_relative_to(ROOT),
          "use a fresh private output outside the checkout")
    paths = json.loads((HERE / "sources.json").read_bytes())
    for path, expected in paths.items():
        raw = (ROOT / path).read_bytes()
        check(sha256(raw).hexdigest() == expected, "different source: " + path)
        if path.endswith(".t.sol"):
            continue
        if path.startswith("research/thousand_link/"):
            source = raw.decode().replace("\r\n", "\n").replace("ThousandCodec", "ManyCodec")
            transform = {"ThousandCodec.sol": _codec, "ThousandOpenings.sol": _openings,
                         "ThousandLink.sol": _link}[Path(path).name]
            raw = transform(source, size).encode()
            path = path.replace("thousand_link/Thousand", "many_link/Many")
        target = work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    return work


def build(work, size):
    dest = generate(work, size)
    subprocess.run(["forge", "fmt", "research/many_link"], cwd=dest,
                   stdin=subprocess.DEVNULL, check=True)
    subprocess.run(["forge", "build", "--offline", "--no-cache", "-j", "2", LINK],
                   cwd=dest, stdin=subprocess.DEVNULL, check=True)
    out = dest / "work/foundry-out"
    for name in ("ManyLink", "ManyOpenings"):
        spec = json.loads((out / f"{name}.sol/{name}.json").read_bytes())
        runtime = len(bytes.fromhex(spec["deployedBytecode"]["object"][2:]))
        init = len(bytes.fromhex(spec["bytecode"]["object"][2:]))
        print(size, name, "runtime", runtime, "init", init)
        check(runtime <= 24576 and init + (640 if name == "ManyLink" else 0) <= 49152,
              "oversized reader")
        if name == "ManyLink":
            selectors = {key.split("(")[0]: value for key, value in spec["methodIdentifiers"].items()}
            check(SELECTORS.items() <= selectors.items(), "wire changed")
    return out
