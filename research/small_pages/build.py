"""Derive only the 1,000-seat small-page role verifier in a fresh directory."""

from hashlib import sha256
import json
from pathlib import Path
from sys import argv
import shutil

from eth_hash.auto import keccak
from reader.codec import check
from research.long_link.build import ROOT, replace
from research.long_slim.build import cut
from research.ordered_roles.build import source as original
from research.thousand_prefix.build import compile_only
from tools.r19.sepolia import raw

HERE = Path(__file__).resolve().parent
TARGET = "research/small_pages"
PAGE = 40
COUNT = 1000
PROOF = "RoleProof"
ROLE = "ThousandDuties"


def guard(work):
    parent = work.resolve().parent
    check(shutil.disk_usage(parent).free > 19 * (1 << 30) + 5 * (1 << 20), "disk guard")
    check(sum(p.stat().st_size for p in parent.rglob("*") if p.is_file()) < 135 * (1 << 20), "output guard")


def sources():
    src = replace(original(COUNT), "private constant PAGE = 100;", "private constant PAGE = 40;")
    # Lift the exact native proof, preimage and page checks, preserving the
    # caller's authenticated inputs and checking the helper runtime at birth.
    first = "        bytes calldata value = StateProof.verify("
    last = "        assignment = grant;"
    core = src[src.index(first):src.index(last)]
    core = replace(core, "prefix.schedule(0)", "schedule")
    core = replace(core, "bytes32 grant =", "grant =")
    core = replace(core, "bytes32 openings =", "openings =")
    constants = src[src.index("    uint32 private constant DAY"):src.index("    // key ID")]
    helper = """// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;
import {StateProof} from "../../src/r19/StateProof.sol";

/// This immutable helper opens the registration. It has no write path.
contract RoleProof {
    error WrongRecord();
""" + constants + """
    constructor() {
        if (block.chainid != 31337) revert WrongRecord();
    }

    function check(
        bytes32 authority, bytes32 network, bytes32 configPin, bytes32 roster, bytes32 schedule,
        bytes32[] calldata rows, bytes32[] calldata heads, bytes calldata proof
    ) external pure returns (bytes32 grant, bytes32 openings, bytes32[PAGES] memory pages) {
        if (rows.length != COUNT || heads.length != COUNT) revert WrongRecord();
""" + core + """    }
}
"""
    src = replace(src, 'import {StateProof} from "../../src/r19/StateProof.sol";',
                  'import {RoleProof} from "./RoleProof.sol";')
    src = replace(src, "    constructor(BlsWindow window, bytes memory init) {", """    RoleProof public immutable proofReader;

    constructor(BlsWindow window, bytes memory init, RoleProof helper) {
        if (address(helper).codehash != keccak256(type(RoleProof).runtimeCode)) revert BadSetup();
        proofReader = helper;""")
    src = cut(src, first, last, """        (bytes32 grant, bytes32 openings, bytes32[PAGES] memory parts) =
            proofReader.check(authority, network, configPin, roster, prefix.schedule(0), rows, heads, proof);
        pages = parts;
""")
    keys = (HERE.parent / "ordered_roles/OrderedKeys.sol").read_text()
    keys = replace(keys, "100 rows", "40 rows")
    keys = replace(keys, "(seats + 99) / 100", "(seats + 39) / 40")
    keys = replace(keys, "div(seat, 100)", "div(seat, 40)")
    keys = replace(keys, "mod(seat, 100)", "mod(seat, 40)")
    # The parent owns the authenticated prefix and page commitments. The
    # same stateless helper also checks each packed page and global order.
    key = src[src.index("    function _key("):src.index("    /// The full page hash")]
    fields = src[src.index("    uint256 private constant WIDTH"):src.index("    BlsWindow public immutable")]
    page = src[src.index("        bytes32[] memory ids ="):src.index("        if (part != pages[page])")]
    page = replace(page, "SeatIds(address(prefix))", "RoleIds(prefix)")
    helper = replace(helper, "/// This immutable helper", """import {OrderedKeys} from "./OrderedKeys.sol";
import {NativeShs} from "../../test/r19/shs/NativeShs.sol";

interface RoleIds {
    function idsRange(uint32 day, uint32 start, uint32 count) external view returns (bytes32[] memory);
}

/// This immutable helper""")
    helper = helper.rstrip()[:-1] + """
    error WrongRoleKey();
    error WrongPage();
""" + fields + key + """
    function pageHash(address prefix, uint32 page, bytes calldata packed) external view returns (bytes32) {
        if (page >= PAGES || packed.length != PAGE * WIDTH) revert WrongPage();
""" + page + """        return part;
    }

    function ordered(address[] memory locations, bytes calldata order) external view returns (bool) {
        return OrderedKeys.valid(locations, COUNT, order);
    }

    function createVerifier(bytes calldata init) external returns (NativeShs) {
        return new NativeShs(init);
    }
}
"""
    src = replace(src, "NativeShs public immutable verifier;", "NativeShs public verifier;")
    src = replace(src, "BlsWindow window, bytes memory init, RoleProof helper", "BlsWindow window, RoleProof helper")
    src = replace(src, "        verifier = new NativeShs(init);\n", "")
    src = replace(src, "    /// Recompute both full native arrays", """    /// Any caller can supply the original pinned verifier creation.
    /// The native constructor checks both creation and deployed code.
    function startVerifier(bytes calldata init) external {
        if (block.chainid != 31337 || address(verifier) != address(0) || msg.data.length > 125000) revert BadSetup();
        verifier = proofReader.createVerifier(init);
    }

    /// Recompute both full native arrays""")
    src = replace(src, "assignment != 0 || rows.length", "assignment != 0 || address(verifier) == address(0) || rows.length")
    src = cut(src, "    function _key(", "    /// The full page hash", "")
    src = cut(src, "        bytes32[] memory ids =", "        if (part != pages[page])",
              "        bytes32 part = proofReader.pageHash(address(prefix), page, packed);\n")
    src = replace(src, "OrderedKeys.valid(locations, COUNT, order)", "proofReader.ordered(locations, order)")
    src = cut(src, 'import {OrderedKeys}', '/// Read-only fixture data.', "")
    src = cut(src, "    bytes32 private constant EMPTY", "    BlsWindow public immutable", "")
    return {"OrderedKeys.sol": keys, "RoleProof.sol": helper, "ThousandDuties.sol": src}


def build(work):
    work = Path(work).resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "choose new external directory")
    guard(work)
    for path, pin in json.loads((HERE.parent / "thousand_prefix/sources.json").read_bytes()).items():
        if path in ("research/thousand_prefix/SeatBook.sol", "test/r19/scale/UnitRoster.sol"):
            continue
        data = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == pin, "changed dependency " + path)
        target = work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (work / TARGET).mkdir(parents=True)
    for file, source in sources().items():
        (work / TARGET / file).write_bytes(source.encode())
    guard(work)
    compile_only(work, TARGET + "/ThousandDuties.sol")
    out = work / "work/foundry-out"
    for key in (PROOF, ROLE, "NativeShs"):
        info = json.loads((out / (key + ".sol") / (key + ".json")).read_bytes())
        code = raw(info["bytecode"]["object"])
        runtime = raw(info["deployedBytecode"]["object"])
        print(key, len(code), len(runtime), keccak(code).hex(), keccak(runtime).hex())
    return out


if __name__ == "__main__":
    print(build(argv[1]))
