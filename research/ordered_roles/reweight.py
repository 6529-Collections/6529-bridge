"""Adapt the frozen fast reader to the short prefix's packed successor weights."""

from pathlib import Path
from sys import argv
import shutil

from reader.codec import check
from research.descriptor_keys.build import role
from research.descriptor_speed.compare import SOURCE, artifact, sha
from research.long_link.build import ROOT
from research.long_slim.build import cut
from research.thousand_prefix.build import compile_only

HERE = Path(__file__).resolve().parent
PACKED = """    // Day 20747 uses STOP followed by packed big-endian uint64 weights.
    // Check the entire runtime against the authenticated successor list.
    function _authenticateWeights(uint256 size) private view {
        bytes memory weights = prefix.activeWeights(20747);
        if (weights.length != 8 * size) revert BadRoles();
        address[] memory pages = _weightPages(size);
        for (uint256 j; j < pages.length; ++j) {
            address page = pages[j];
            uint256 remain = size - 128 * j;
            uint256 n = remain < 128 ? remain : 128;
            bytes memory payload = new bytes(1 + 8 * n);
            uint256 missing;
            assembly ("memory-safe") {
                let data := add(add(weights, 32), shl(10, j))
                let end := add(data, shl(3, n))
                mcopy(add(payload, 33), data, shl(3, n))
                for { let ptr := data } lt(ptr, end) { ptr := add(ptr, 8) } {
                    missing := or(missing, iszero(and(mload(sub(ptr, 24)), 0xffffffffffffffff)))
                }
            }
            if (missing != 0 || page.code.length != payload.length || page.codehash != keccak256(payload)) {
                revert BadRoles();
            }
        }
    }

"""


def source():
    path = HERE.parent / "descriptor_speed/DescriptorKeys.sol"
    check(sha(path) == SOURCE, "reader changed")
    src = cut(path.read_text(), "    // The nonce is only a locator.", "    // The first eight words", PACKED)
    offset = "add(33, mul(and(index, 127), 169))"
    check(src.count(offset) == 2, "unexpected layout")
    return src.replace(offset, "add(1, shl(3, and(index, 127)))")


def build(work, original, size):
    work, original = Path(work).resolve(), Path(original).resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "choose a fresh external directory")
    directory = work / "research/descriptor_speed"
    directory.mkdir(parents=True)
    (work / "foundry.toml").write_bytes((ROOT / "foundry.toml").read_bytes().replace(b"\r\n", b"\n"))
    (directory / "DescriptorKeys.sol").write_bytes(source().encode())
    compile_only(work, "research/descriptor_speed/DescriptorKeys.sol")
    out = work / "work/foundry-out"
    name = role(size)
    dest = artifact(out, name)
    dest.parent.mkdir()
    shutil.copyfile(artifact(original, name), dest)
    return out


if __name__ == "__main__":
    print(build(argv[1], argv[2], int(argv[3])))
