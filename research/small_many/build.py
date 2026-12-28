"""Compose the modular role verifier with content-addressed native arrays."""
from pathlib import Path
from hashlib import sha256
from sys import argv
import json

from reader.codec import check
from research.long_link.build import ROOT, replace
from research.long_slim.build import cut
from research.small_pages.build import sources as small, guard
from research.thousand_prefix.build import compile_only
from tools.r19.sepolia import raw

BASE = Path(__file__).resolve().parent.parent
ROLE = "ManyDuties"
PROOF = "RoleProof"
TARGET = "research/small_many"
GROUP = 128
PAGE = 40


def arrays():
    src = (BASE / "many_roles/GrantArrays.sol").read_text()
    src = replace(src, "GROUP = 300;", f"GROUP = {GROUP};")
    src = replace(src, "mapping(bytes32 => address) public chunks;",
                  "mapping(address => mapping(bytes32 => address)) public chunks;")
    src = replace(src, "function _publish(bytes calldata data) internal {",
                  "function store(bytes calldata data) external returns (address) {")
    src = replace(src, "        emit Published(digest, location);", "        return location;")
    check(src.count("chunks[") == 3, "different array builder")
    return src.replace("chunks[", "chunks[msg.sender][")


def sources(size):
    check(size in (2000, 4096), "expected closed large trial")
    source = small()
    src, helper = source["ThousandDuties.sol"], source["RoleProof.sol"]
    def common(s):
        s = replace(s, "COUNT = 1000;", f"COUNT = {size};")
        return replace(s, "PAGES = COUNT / PAGE;", "PAGES = (COUNT + PAGE - 1) / PAGE;")
    src, helper = common(src), common(helper)
    src = replace(src, "contract ThousandDuties {", "contract ManyDuties {")
    src = replace(src, "1,000-seat", f"{size:,}-seat")
    src = replace(src, "private constant COUNT", "public constant COUNT")
    check(src.count("uint256[4] memory eligible") == 4, "different committee masks")
    src = src.replace("uint256[4] memory eligible", f"uint256[{(size + 255) // 256}] memory eligible")
    src = replace(src, "committee.length != 125", f"committee.length != {size // 8}")
    helper = replace(helper, "/// This immutable helper opens the registration. It has no write path.",
                     'import {Candidate, GrantArrays} from "./GrantArrays.sol";')
    helper = replace(helper, "contract RoleProof {", "contract RoleProof is GrantArrays {")
    helper = cut(helper, "        bytes32[] calldata rows,", "        bytes calldata value =",
                 """        bytes32[] calldata digests, bytes calldata proof
    ) external returns (bytes32 grant, bytes32 openings, address commitments) {
        (bytes32[] memory rows, bytes32[] memory heads) = _read(digests, COUNT);
        bytes32[PAGES] memory pages;
""")
    helper = replace(helper, "i < (page + 1) * PAGE;", "i < (page + 1) * PAGE && i < COUNT;")
    helper = replace(helper, "            pages[page] = part;\n        }", """            pages[page] = part;
        }
        // The checked, fixed-length array is contiguous after the leading STOP.
        commitments = address(new Candidate(abi.encode(pages)));""")
    helper = cut(helper, "    function pageHash(", "\n        bytes32 part;", """    function pageHash(address prefix, uint32 page, bytes calldata packed) external view returns (bytes32) {
        if (page >= PAGES) revert WrongPage();
        uint32 width = COUNT - PAGE * page;
        if (width > PAGE) width = PAGE;
        if (packed.length != width * WIDTH) revert WrongPage();
        bytes32[] memory ids = RoleIds(prefix).idsRange(DAY, page * PAGE, width);
        if (ids.length != width) revert WrongPage();
""")
    helper = replace(helper, "i < PAGE; ++i", "i < width; ++i")
    src = replace(src, "bytes32[PAGES] private pages;", "address public pages;")
    src = cut(src, "    /// Recompute both", "        assignment = grant;", """    event Published(bytes32 indexed digest, address location);

    function chunks(bytes32 digest) external view returns (address) {
        return proofReader.chunks(address(this), digest);
    }

    function publish(bytes calldata data) external {
        if (assignment != 0 || msg.data.length > 125000) revert BadSetup();
        address location = proofReader.store(data);
        emit Published(keccak256(data), location);
    }

    function register(bytes32[] calldata digests, bytes calldata proof) external {
        if (block.chainid != 31337 || assignment != 0 || address(verifier) == address(0) || msg.data.length > 125000) {
            revert BadSetup();
        }
        (bytes32 grant, bytes32 openings, address parts) =
            proofReader.check(authority, network, configPin, roster, prefix.schedule(0), digests, proof);
        if (parts.code.length != 1 + PAGES * 32) revert WrongRecord();
        pages = parts;
""")
    src = replace(src, "                || packed.length != PAGE * WIDTH || msg.data.length > 125000",
                  "                || msg.data.length > 125000")
    src = replace(src, "        if (part != pages[page]) revert WrongPage();", """        bytes32 expected;
        address location = pages;
        uint256 offset = 1 + 32 * uint256(page);
        assembly ("memory-safe") {
            extcodecopy(location, 0, offset, 32)
            expected := mload(0)
        }
        if (part != expected) revert WrongPage();""")
    return {"OrderedKeys.sol": source["OrderedKeys.sol"], "GrantArrays.sol": arrays(),
            "RoleProof.sol": helper, "ManyDuties.sol": src}


def build(work, size):
    work = Path(work).resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "choose new external directory")
    guard(work)
    generated = sources(size)
    for path, pin in json.loads((BASE / "thousand_prefix/sources.json").read_bytes()).items():
        if path in ("research/thousand_prefix/SeatBook.sol", "test/r19/scale/UnitRoster.sol"):
            continue
        data = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == pin, "changed dependency " + path)
        target = work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (work / TARGET).mkdir(parents=True)
    for file, src in generated.items():
        (work / TARGET / file).write_bytes(src.encode())
    guard(work)
    compile_only(work, TARGET + "/ManyDuties.sol")
    out = work / "work/foundry-out"
    for key in (PROOF, ROLE, "NativeShs"):
        info = json.loads((out / (key + ".sol") / (key + ".json")).read_bytes())
        code = raw(info["bytecode"]["object"])
        runtime = raw(info["deployedBytecode"]["object"])
        print(size, key, len(code), len(runtime), sha256(runtime).hexdigest(), flush=True)
    return out


if __name__ == "__main__":
    for n in argv[2:]:
        build(Path(argv[1]) / ("b" + n), int(n))
