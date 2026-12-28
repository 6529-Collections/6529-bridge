"""Generate the local Trial 05 reader from the unchanged native replay sources."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path

from eth_hash.auto import keccak

from reader.codec import check
from research.long_link.build import ROOT, replace
from research.long_slim.build import cut

HERE = Path(__file__).resolve().parent
BOOK = "research/thousand_prefix/SeatBook.sol"
NATIVE = "test/r19/native/NativeRelay.sol"
EVIDENCE = "test/r19/native/NativeEvidence.sol"
WINDOW = "test/r19/shs/BlsWindow.sol"


def evidence(source):
    # 1,000 seats, one exact committee of 125 per duty. Use the full
    # counts as MSM multiplicities and a separate 125-bit inclusion mask.
    source = replace(source, "uint32 participants;", "uint256 participants;")
    source = replace(source, "bytes[] calldata committee", "bytes calldata committee")
    source = replace(source, "uint256 n = committee.length;", "uint256 n = 125;")
    source = replace(source, "n == 0 || n > 32", "committee.length != n * 128")
    return cut(source, "        bytes memory signers;", "        if (vote.participants == 0)", """        bytes memory signers = new bytes(n * 160);
        uint256 used;
        for (uint256 i; i < n; ++i) {
            uint16 count = uint16(bytes2(v[158 + 2 * i:]));
            if (count == 0) continue;
            assembly ("memory-safe") {
                let pos := add(add(signers, 32), used)
                calldatacopy(pos, add(committee.offset, shl(7, i)), 128)
                mstore(add(pos, 128), and(count, 65535))
            }
            vote.participants |= uint256(1) << i;
            used += 160;
        }
        assembly ("memory-safe") { mstore(signers, used) }
""")


def relay(source, creation):
    source = replace(source, "import {NativeRoster}",
                     'import {SeatBook} from "../../../research/thousand_prefix/SeatBook.sol";\nimport {NativeRoster}')
    source = replace(source, "    mapping(uint64 => mapping(bytes32 => bool)) public seen;",
                     """    SeatBook public book;
    mapping(uint64 => uint256[4]) private masks;""")
    source = cut(source, "    /// Staging a list", "    function finality()", """
    // Check exact initcode and CREATE it here, so the caller cannot supply storage.
    function startBook(bytes calldata creation) external {
        if (block.chainid != 31337 || address(book) != address(0) || keccak256(creation) != 0xHASH) revert WrongBootstrap();
        bytes memory init = creation;
        address instance;
        assembly ("memory-safe") { instance := create(0, add(init, 32), mload(init)) }
        if (instance.code.length == 0) revert WrongBootstrap();
        book = SeatBook(instance);
    }

    function openRoster(uint32 day, uint32 offset, bytes calldata rows, bytes calldata proof) external {
        bytes32 expected = authorized[day];
        NativeRoster.Day storage d = rosters[day];
        if (block.chainid != 31337 || expected == 0 || d.root != 0) revert UnknownRoster();
        (uint32 next, uint64 w, uint64 x, uint64 f) = book.append(day, expected, offset, rows, proof);
        if (next != 1000) return;
        d.root = expected;
        d.w = w;
        d.x = x;
        d.f = f;
        emit ListOpened(day, expected, w, x, f);
    }

    function roster(uint32 day) external view returns (bytes32, uint256, uint64, uint64, uint64) {
        NativeRoster.Day storage d = rosters[day];
        return (d.root, d.root == 0 ? 0 : 1000, d.w, d.x, d.f);
    }

    function bitmap(uint64 epoch) external view returns (uint256[4] memory) {
        return masks[epoch];
    }

    function seen(uint64 epoch, bytes32 id) public view returns (bool) {
        if (epoch >= 36 || rosters[20746].root == 0) return false;
        uint256 i = book.position(20746, id);
        return i < 1000 && (masks[epoch][i / 256] >> (i % 256)) & 1 != 0;
    }

""".replace("0xHASH", "0x" + creation))
    source = cut(source, "        uint32[] memory indices = d.committee", "        if (targets[e].root", """        (uint32[] memory indices, bytes memory keys, uint64[] memory weights) =
            book.duty(_day(v), network, v, _seed(e));
        NativeEvidence.Vote memory vote = verifier.voteEvidence(raw, point, network, d.root, keys);
        uint64 weight;
        uint256[4] memory bits = masks[e];
        for (uint256 i; i < indices.length; ++i) {
            if (((vote.participants >> i) & 1) == 0) continue;
            uint256 index = indices[i];
            uint256 mask = uint256(1) << (index % 256);
            if (bits[index / 256] & mask != 0) continue;
            bits[index / 256] |= mask;
            weight += weights[i];
        }
        masks[e] = bits;
""")
    source = cut(source, "        if (d.proposer(", "        _checkDay(fields, nextSlot);", """        if (fields.ruleVersion != 1) revert WrongBranch();
        (, bytes32 primary, bytes memory key) = book.primary(_day(nextSlot), network, nextSlot, _seed(fields.epoch));
        if (primary != id) revert WrongBranch();
        (bytes32 root, bytes32 newMix, bytes[] memory items) = verifier.blockEvidence(frame, head, mix, key);
""")
    return source


def window(source):
    source = replace(source, "        return rosters[day].ids;", """        return book.idsRange(day, 0, 1000);
    }

    function idsRange(uint32 day, uint32 start, uint32 count) external view returns (bytes32[] memory) {
        _ready();
        return book.idsRange(day, start, count);
    }

    function activeWeights(uint32 day) external view returns (bytes memory) {
        _ready();
        return book.activeWeights(day);""")
    source = cut(source, "        NativeRoster.Day storage d = rosters[day];\n        if ((day", "    function committeeAt(",
                 """        return book.active(day, index);
    }

""")
    source = replace(source, "        return rosters[atSlot < START ? 20746 : 20747].committee(network, atSlot, seed);",
                     "        return book.committee(network, atSlot, seed);")
    source = replace(source, "        NativeRoster.Day storage d = rosters[20747];\n", "")
    source = replace(source, "index >= d.ids.length", "index >= 1000")
    source = cut(source, "        id = d.ids[index];", "    /// Only a duty", """        uint32 position;
        (position, id,) = book.primary(20747, network, atSlot, seed);
        if (position != index) revert WrongDuty();
    }

""")
    return cut(source, "        indices = committeeAt(duty", "        vote = verifier.voteEvidence", """        _ready();
        bytes memory keys;
        (indices, keys,) = book.duty(20746, network, duty, initialSeed(35));
        NativeRoster.Day storage d = rosters[20746];
""")


def artifact(out, name):
    return json.loads((out / (name + ".sol") / (name + ".json")).read_bytes())


def bytecodes(out, name):
    obj = artifact(out, name)
    return tuple(bytes.fromhex(obj[k]["object"].removeprefix("0x")) for k in ("bytecode", "deployedBytecode"))


def fingerprint(out):
    result = {}
    for name in ("BlsWindow", "SeatBook", "NativeEvidence", "NativeBody"):
        code = bytecodes(out, name)
        result[name] = dict(size=[len(v) for v in code], keccak=[keccak(v).hex() for v in code])
    return result


def verify_build(out):
    check(fingerprint(out) == json.loads((HERE / "build.json").read_bytes()), "different prefix bytecode")


def compile_only(work, target):
    subprocess.run(["forge", "build", target, "--root", str(work), "--offline", "-j", "2"],
                   cwd=work, check=True, stdin=subprocess.DEVNULL)


def build(work):
    work = Path(work).resolve()
    check(not work.exists() and not work.is_relative_to(ROOT), "choose a new external directory")
    work.mkdir()
    for name, expected in json.loads((HERE / "sources.json").read_bytes()).items():
        data = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(data).hexdigest() == expected, "different input " + name)
        path = work / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
    out = work / "work/foundry-out"
    compile_only(work, BOOK)
    code_hash = keccak(bytecodes(out, "SeatBook")[0]).hex()
    for name, change in ((WINDOW, window), (EVIDENCE, evidence), (NATIVE, lambda s: relay(s, code_hash))):
        path = work / name
        path.write_bytes(change(path.read_text()).encode())
    compile_only(work, WINDOW)
    check(keccak(bytecodes(out, "SeatBook")[0]).hex() == code_hash, "different book initcode")
    verify_build(out)
    return out
