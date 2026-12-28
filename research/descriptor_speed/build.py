"""Compile only the reader. Reuse the frozen role artifacts verbatim."""

from pathlib import Path
import shutil
import sys

from eth_hash.auto import keccak
import json
from reader.codec import check
from research.descriptor_keys.checks import pinned, READER
from research.descriptor_keys.build import role
from research.thousand_prefix.build import compile_only
from tools.r19.sepolia import ROOT, raw
from .compare import artifact, sha, BASE, READER_CREATION, SOURCE

# Optional independent subclass. Exercise every weight through the internal API
# including voters absent from the nine frames. Exclude this from benchmark gas.
PROBE = """// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {DescriptorKeys as Base} from "./Base.sol";

contract DescriptorKeys is Base {
    constructor(address checker, uint32 size) Base(checker, size) {
        bytes memory weights = prefix.activeWeights(20747);
        address[] memory pages = _weightPages(count);
        for (uint32 i; i < count; ++i) {
            uint64 expected;
            assembly ("memory-safe") {
                expected := and(mload(add(add(weights, 8), shl(3, i))), 0xffffffffffffffff)
            }
            if (_weight(pages, i) != expected) revert BadSigner();
        }
    }
}
"""


def build(legacy, work, probe=False):
    legacy, work = Path(legacy).resolve(), Path(work).resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "choose a fresh external directory")
    pins = pinned(legacy / "pins.json", BASE)
    source = Path(__file__).with_name("DescriptorKeys.sol")
    check(sha(source) == SOURCE, "different reader source")
    directory = work / "research/descriptor_speed"
    directory.mkdir(parents=True)
    config = (ROOT / "foundry.toml").read_bytes().replace(b"\r\n", b"\n")
    check(keccak(config) == keccak((legacy / "v1000/foundry.toml").read_bytes()), "different compiler settings")
    (work / "foundry.toml").write_bytes(config)
    if probe:
        (directory / "Base.sol").write_bytes(source.read_bytes())
        (directory / "DescriptorKeys.sol").write_bytes(PROBE.encode())
    else:
        (directory / "DescriptorKeys.sol").write_bytes(source.read_bytes())
    compile_only(work, "research/descriptor_speed/DescriptorKeys.sol")
    out = work / "work/foundry-out"
    if not probe:
        reader = json.loads(artifact(out, READER).read_bytes())
        check("0x" + keccak(raw(reader["bytecode"]["object"])).hex() == READER_CREATION,
              "wrong reader constructor")
    for size, trial in [(1000, "05"), (2000, "06")]:
        name = role(size)
        old = artifact(legacy / ("v" + str(size)) / "work/foundry-out", name)
        data = json.loads(old.read_bytes())
        check("0x" + keccak(raw(data["bytecode"]["object"])).hex() == pins[trial]["contracts"][name]["creation"],
              "different role contract")
        target = artifact(out, name)
        target.parent.mkdir()
        shutil.copyfile(old, target)
    return out


if __name__ == "__main__":
    check(len(sys.argv) == 3 or sys.argv[3:] == ["--probe"], "expected baseline and new work directory")
    print(build(*sys.argv[1:3], probe=len(sys.argv) == 4))
