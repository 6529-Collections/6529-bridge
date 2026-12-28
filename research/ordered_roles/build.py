"""Build the ordered-key variant from each frozen role reader."""

from hashlib import sha256
import json
from pathlib import Path
from sys import argv

from reader.codec import check
from research.descriptor_keys.build import derive, role
from research.descriptor_speed.compare import SOURCE
from research.long_link.build import ROOT, replace
from research.long_slim.build import cut
from research.thousand_prefix.build import compile_only

HERE = Path(__file__).resolve().parent
COMPLETE = """
    }

    /// Only complete, immutable tables may be checked. Any sender may
    /// retry the entire witness. No failed order or partial progress sticks.
    function complete(bytes calldata order) external {
        if (
            block.chainid != 31337 || assignment == 0 || manifest != 0 || opened != PAGES
                || msg.data.length > 125000
        ) revert BadSetup();
        address[] memory locations = new address[](PAGES);
        for (uint256 i; i < PAGES; ++i) {
            locations[i] = tables[i];
        }
        if (!OrderedKeys.valid(locations, COUNT, order)) revert WrongRoleKey();
        manifest = keccak256(
            abi.encode(
                keccak256("6529.TrialManifest.v1"), configPin, assignment, promises, prefix.head(), uint16(1)
            )
        );
        if (manifest == 0) revert BadSetup();
        emit Ready(manifest);
    }

"""


def source(size):
    old = derive(size)
    src = replace(old, "interface SeatIds", 'import {OrderedKeys} from "./OrderedKeys.sol";\n\ninterface SeatIds')
    src = replace(src, "    mapping(bytes32 => bool) private used;\n", "")
    src = cut(src, "    function _key(", "    function openPage(", """    function _key(bytes calldata key) private pure returns (bytes32 h) {
        h = keccak256(key);
        if (h == EMPTY) revert WrongRoleKey();
    }

    /// The full page hash binds all keys before the final order check.
""")
    return cut(src, "\n        if (opened == PAGES)", "    /// The selected 40-byte key", COMPLETE)


def build(work, size):
    work = Path(work).resolve()
    name = role(size)
    check(not work.exists() and not work.is_relative_to(ROOT), "choose a fresh external directory")
    files = json.loads((HERE.parent / "thousand_prefix/sources.json").read_bytes())
    for path, pin in files.items():
        if path in ("research/thousand_prefix/SeatBook.sol", "test/r19/scale/UnitRoster.sol"):
            continue
        data = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == pin, "changed dependency " + path)
        target = work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    folder = work / "research/ordered_roles"
    folder.mkdir(parents=True)
    if size != 1000:
        (folder / "GrantArrays.sol").write_bytes((HERE.parent / "many_roles/GrantArrays.sol").read_bytes())
    (folder / (name + ".sol")).write_bytes(source(size).encode())
    (folder / "OrderedKeys.sol").write_bytes((HERE / "OrderedKeys.sol").read_bytes())
    reader = (HERE.parent / "descriptor_speed/DescriptorKeys.sol").read_bytes()
    check(sha256(reader).hexdigest() == SOURCE, "different frame reader")
    (folder / "DescriptorKeys.sol").write_bytes(reader)
    compile_only(work, "research/ordered_roles")
    return work / "work/foundry-out"


if __name__ == "__main__":
    for arg in argv[2:]:
        print(build(Path(argv[1]) / ("b" + arg), int(arg)), flush=True)
