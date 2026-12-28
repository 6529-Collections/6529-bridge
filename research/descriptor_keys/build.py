"""Rebuild the original registered roles with just the extra read-only getter."""

from hashlib import sha256
from pathlib import Path
import json

from reader.codec import check
from research.many_roles.build import generate, PIN
from research.thousand_prefix.build import compile_only
from tools.r19.sepolia import ROOT

HERE = Path(__file__).resolve().parent
GETTER = """
    /// The original page constructor stores STOP followed by 184 bytes per row.
    /// Readers see only complete, authenticated tables.
    function descriptorTables() external view returns (bytes32, address[] memory locations) {
        if (block.chainid != 31337 || manifest == 0 || opened != PAGES) revert BadSetup();
        locations = new address[](PAGES);
        for (uint256 i; i < PAGES; ++i) {
            locations[i] = tables[i];
        }
        return (assignment, locations);
    }
"""


def role(size):
    check(size in (1000, 2000, 4096), "unsupported duty roster")
    return "ThousandDuties" if size == 1000 else "ManyDuties"


def derive(size):
    if size == 1000:
        source = (HERE.parent / "thousand_roles/ThousandDuties.sol").read_text()
        check(sha256(source.encode()).hexdigest() == PIN, "different frozen role source")
    else:
        source = generate(size)
    check(source.rstrip().endswith("}"), "missing role contract")
    return source.rstrip()[:-1] + GETTER + "}\n"


def build(work, size):
    work = Path(work).resolve()
    name = role(size)
    check(not work.exists() and not work.is_relative_to(ROOT), "choose a fresh external directory")
    work.mkdir()
    files = json.loads((HERE.parent / "thousand_prefix/sources.json").read_bytes())
    for path, pin in files.items():
        if path in ("research/thousand_prefix/SeatBook.sol", "test/r19/scale/UnitRoster.sol"):
            continue
        data = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == pin, "changed dependency " + path)
        target = work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    folder = work / "research/descriptor_keys"
    folder.mkdir(parents=True)
    if size != 1000:
        (folder / "GrantArrays.sol").write_bytes((HERE.parent / "many_roles/GrantArrays.sol").read_bytes())
    (folder / (name + ".sol")).write_bytes(derive(size).encode())
    (folder / "DescriptorKeys.sol").write_bytes((HERE / "DescriptorKeys.sol").read_bytes())
    compile_only(work, "research/descriptor_keys")
    return work / "work/foundry-out"
