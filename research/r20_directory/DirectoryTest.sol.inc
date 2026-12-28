// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {R20Roster as Old} from "./r19/native/BaseR20Roster.sol";
import {R20Roster as New} from "./r19/native/R20Roster.sol";
import {R20Evidence as Ref} from "./r19/native/BaseR20Evidence.sol";
import {R20Evidence, SigGate} from "./r19/native/R20Evidence.sol";
import {StateProof} from "../src/r19/StateProof.sol";
import {CheckpointBls} from "./r19/CheckpointBls.sol";

interface Vm {
    function etch(address, bytes calldata) external;
    function prank(address) external;
    function readFileBinary(string calldata) external view returns (bytes memory);
    function getCode(string calldata) external view returns (bytes memory);
    function expectRevert(bytes4) external;
    function toString(uint256) external pure returns (string memory);
}

// Observe the signers before the existing V36 unit-count fold.
contract Inspect is R20Evidence {
    function gather(bytes calldata v, address directory, uint256 seats, bytes calldata positions)
        external
        view
        returns (bytes memory, uint256)
    {
        require(v.length == 254 + positions.length && positions.length % 2 == 0 && positions.length <= 256);
        return _gather(v, directory, seats, positions);
    }
}

abstract contract DirectoryChecks {
    using New for New.Day;
    using Old for Old.Day;

    struct Aggregate {
        bytes v;
        bytes point;
    }

    struct Inputs {
        bytes[] pages;
        bytes pairs;
        bytes order;
        bytes rows;
        bytes32 network;
        bytes32 roster;
        bytes32 parent;
        bytes previous;
        bytes current;
        Aggregate[] votes;
    }

    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    address constant CONTROLLER = address(bytes20(hex"0dcd1bf9a1b36ce34237eeafef220932846bcd82"));
    address constant GATE = address(bytes20(hex"cf7ed3acca5a467e9e704c703e8d87f634fb0fc9"));
    uint16 immutable n;
    Old.Day oldDay;
    New.Day newDay;
    Old.Book oldBook;
    New.Book newBook;
    Ref baseline;
    Inspect inspector;
    R20Evidence candidate;
    bytes32 network;
    bytes32 previous;
    bytes32 current;

    constructor(uint16 count) {
        n = count;
    }

    function fixture() internal view returns (Inputs memory) {
        return abi.decode(vm.readFileBinary(string.concat("fixtures/", vm.toString(n))), (Inputs));
    }

    function deploy(string memory file) private returns (address a) {
        bytes memory code = vm.getCode(file);
        assembly ("memory-safe") { a := create(0, add(code, 32), mload(code)) }
        require(a != address(0));
    }

    function setUp() external {
        vm.etch(GATE, type(SigGate).runtimeCode);
        require(GATE.codehash == 0x26df49d5191ec69f9a8076feecdb9d676cac3b086e9e8eb79eeb6df37a2d8af6);
        baseline = Ref(deploy("BaseR20Evidence.sol:R20Evidence"));
        require(address(baseline).codehash == 0xb33a74567dd99a2619bba922ac582b4f5953f1759498f3ec9d17be35489b8e3b);
        candidate = R20Evidence(deploy("R20Evidence.sol:R20Evidence"));
        inspector = Inspect(deploy("Directory.t.sol:Inspect"));
        this.setupRoster(fixture());
    }

    function setupRoster(Inputs calldata a) external {
        network = a.network;
        for (uint256 i; i < a.pages.length; ++i) {
            New.stage(newBook, a.pages[i]);
        }
        address directory = New.register(newBook, a.pairs, a.order);
        bytes32 pairs = keccak256(a.pairs);
        oldBook.directories[pairs] = directory;
        oldDay.install(20746, a.roster, pairs, a.rows, oldBook);
        newDay.install(20746, a.roster, pairs, a.rows, newBook);
        require(newDay.count == n && newDay.root == oldDay.root && newDay.directory == oldDay.directory);
        previous = this.seed(a.parent, 32, a.previous);
        current = this.seed(a.parent, 33, a.current);
    }

    function seed(bytes32 root, uint64 epoch, bytes calldata proof) external pure returns (bytes32) {
        bytes calldata value = StateProof.verify(root, abi.encodePacked(uint16(0x0c11), epoch), proof);
        require(value.length == 36 && bytes4(value) == 0x0c110001);
        return bytes32(value[4:]);
    }

    function indexAt(bytes memory positions, uint256 j) private pure returns (uint32 i) {
        require(2 * j + 2 <= positions.length);
        assembly ("memory-safe") { i := and(mload(add(add(positions, 2), mul(2, j))), 65535) }
    }

    function arrays(uint64 slot, bytes32 mix, bytes memory saved)
        private
        view
        returns (bytes[] memory keys, bytes memory positions, bytes memory order)
    {
        (uint32[] memory indices, bytes memory refOrder) = oldDay.committee(network, slot, mix, saved);
        (positions, order) = newDay.packedCommittee(network, slot, mix, saved);
        require(keccak256(order) == keccak256(refOrder) && positions.length == indices.length * 2);
        keys = new bytes[](indices.length);
        for (uint256 j; j < indices.length; ++j) {
            require(indices[j] == indexAt(positions, j));
            keys[j] = oldDay.keyAt(indices[j]);
        }
    }

    function testOrderAndTail() external view {
        bytes memory cached;
        for (uint64 slot = 280; slot < 288; ++slot) {
            (,, cached) = arrays(slot, current, cached);
        }
        (bytes[] memory keys, bytes memory pos,) = arrays(0, current, "");
        require(keys.length == 0 && pos.length == 0);
    }

    function testSignedWindow() external {
        Inputs memory a = fixture();
        bytes memory cached;
        for (uint64 k; k < 7; ++k) {
            (bytes[] memory keys, bytes memory pos, bytes memory order) =
                arrays(279 + k, k == 0 ? previous : current, cached);
            if (k != 0) cached = order;
            Aggregate memory vote = a.votes[k];
            vm.prank(CONTROLLER);
            Ref.Vote memory v = baseline.voteEvidence(vote.v, vote.point, network, a.roster, keys);
            vm.prank(CONTROLLER);
            R20Evidence.Vote memory result =
                candidate.directoryVote(vote.v, vote.point, network, a.roster, newDay.directory, n, pos);
            require(
                result.participants == (uint256(1) << (n / 8)) - 1
                    && keccak256(abi.encode(v)) == keccak256(abi.encode(result))
            );
            require(
                keccak256(abi.encode(candidate.voteEvidence(vote.v, vote.point, network, a.roster, keys)))
                    == keccak256(abi.encode(v))
            );
        }
    }

    function testPackingAndCounts() external view {
        Aggregate memory vote = fixture().votes[0];
        uint256 m = n / 8;
        bytes memory pos = new bytes(m * 2);
        bytes memory expected;
        uint256 mask;
        for (uint256 j; j < m; ++j) {
            // The last position selects the last row of the last page.
            uint256 i = (n - m) + j;
            pos[2 * j] = bytes1(uint8(i >> 8));
            pos[2 * j + 1] = bytes1(uint8(i));
            uint256 count = j == 0 ? 2 : j == m - 1 ? 65535 : j == m / 2 ? 1 : 0;
            vote.v[158 + 2 * j] = bytes1(uint8(count >> 8));
            vote.v[159 + 2 * j] = bytes1(uint8(count));
            if (count != 0) {
                expected = bytes.concat(expected, oldDay.keyAt(i), bytes32(count));
                mask |= uint256(1) << j;
            }
        }
        (bytes memory keys, uint256 used) = inspector.gather(vote.v, newDay.directory, n, pos);
        require(keccak256(keys) == keccak256(expected) && used == mask);
    }

    function testShortTailsAndSparseMasks() external view {
        // The registered directory is real. These short count vectors are
        // layout checks before signature verification, not signed claims.
        for (uint256 m = 1; m <= 33; m += 8) {
            bytes memory positions = new bytes(2 * m);
            bytes memory counts = new bytes(254 + 2 * m);
            for (uint256 j; j < m; ++j) {
                uint256 i = n - m + j;
                positions[2 * j] = bytes1(uint8(i >> 8));
                positions[2 * j + 1] = bytes1(uint8(i));
                require(indexAt(positions, j) == i);
            }
            counts[157 + 2 * m] = bytes1(uint8(1));
            (bytes memory keys, uint256 used) = inspector.gather(counts, newDay.directory, n, positions);
            require(used == uint256(1) << (m - 1));
            require(keccak256(keys) == keccak256(bytes.concat(oldDay.keyAt(n - 1), bytes32(uint256(1)))));
        }
    }

    function rejectedCount(Aggregate memory vote, bytes[] memory keys, bytes memory pos) private {
        vm.expectRevert(CheckpointBls.BadSignature.selector);
        vm.prank(CONTROLLER);
        baseline.voteEvidence(vote.v, vote.point, network, newDay.root, keys);
        vm.expectRevert(CheckpointBls.BadSignature.selector);
        vm.prank(CONTROLLER);
        candidate.directoryVote(vote.v, vote.point, network, newDay.root, newDay.directory, n, pos);
    }

    function testMultiplicityAndAbsent() external {
        Aggregate memory vote = fixture().votes[0];
        (bytes[] memory keys, bytes memory pos,) = arrays(279, previous, "");
        uint256 j = 159 + pos.length - 2;
        vote.v[j] = bytes1(uint8(2));
        rejectedCount(vote, keys, pos);
        vote.v[j] = 0;
        rejectedCount(vote, keys, pos);
        for (uint256 i; i < pos.length; ++i) {
            vote.v[158 + i] = 0;
        }
        vm.expectRevert(R20Evidence.BadVote.selector);
        vm.prank(CONTROLLER);
        candidate.directoryVote(vote.v, vote.point, network, newDay.root, newDay.directory, n, pos);
    }

    function testShapeAndCaller() external {
        Aggregate memory vote = fixture().votes[0];
        (, bytes memory pos,) = arrays(279, previous, "");
        vm.expectRevert(R20Evidence.BadVote.selector);
        candidate.directoryVote(vote.v, vote.point, network, newDay.root, newDay.directory, n, pos);
        vm.expectRevert(R20Evidence.BadVote.selector);
        vm.prank(CONTROLLER);
        candidate.directoryVote(vote.v, vote.point, network, newDay.root, newDay.directory, n - 1, pos);
        vm.expectRevert(R20Evidence.BadVote.selector);
        vm.prank(CONTROLLER);
        candidate.directoryVote(
            vote.v, vote.point, network, newDay.root, newDay.directory, n, bytes.concat(pos, hex"01")
        );
        // Even an absent vote must name an in-range member.
        pos[pos.length - 2] = bytes1(uint8(n >> 8));
        pos[pos.length - 1] = bytes1(uint8(n));
        vote.v[157 + pos.length] = 0;
        vm.expectRevert(R20Evidence.BadVote.selector);
        vm.prank(CONTROLLER);
        candidate.directoryVote(vote.v, vote.point, network, newDay.root, newDay.directory, n, pos);
    }
}

contract Window256 is DirectoryChecks {
    constructor() DirectoryChecks(256) {}
}

contract Window1024 is DirectoryChecks {
    constructor() DirectoryChecks(1024) {}
}
