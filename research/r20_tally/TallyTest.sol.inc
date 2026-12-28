// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {R20Roster as Base} from "./r19/native/R20Roster.sol";
import {R20Roster as Tally} from "./r19/native/Tally.sol";
import {R20Roster as Rows} from "./r19/native/Rows.sol";

interface Vm {
    function readFileBinary(string calldata) external view returns (bytes memory);
    function expectRevert(bytes4) external;
    function toString(uint256) external pure returns (string memory);
}

abstract contract TallyCheck {
    using Base for Base.Day;
    using Tally for Tally.Day;
    using Rows for Rows.Day;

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
    Base.Day prior;
    Tally.Day simple;
    Rows.Day moved;
    Base.Book priorBook;
    Tally.Book simpleBook;
    Rows.Book movedBook;
    uint16 immutable n;

    constructor(uint16 count) {
        n = count;
    }

    function vector() private view returns (Inputs memory) {
        return abi.decode(vm.readFileBinary(string.concat("fixtures/", vm.toString(n))), (Inputs));
    }

    function setUp() external {
        this.init(vector());
    }

    function init(Inputs calldata a) external {
        for (uint256 i; i < a.pages.length; ++i) {
            Base.stage(priorBook, a.pages[i]);
        }
        address dir = Base.register(priorBook, a.pairs, a.order);
        bytes32 pairs = keccak256(a.pairs);
        simpleBook.directories[pairs] = dir;
        movedBook.directories[pairs] = dir;
        prior.install(20746, a.roster, pairs, a.rows, priorBook);
        simple.install(20746, a.roster, pairs, a.rows, simpleBook);
        moved.install(20746, a.roster, pairs, a.rows, movedBook);
        require(prior.root == simple.root && prior.root == moved.root && prior.count == n);
    }

    function referenceTally(Base.Day storage d, bytes memory indices, uint256 participants, uint256[4] memory included)
        private
        view
        returns (uint64)
    {
        // BASE_V37
        return active;
    }

    function compare(bytes calldata input) external {
        prior.prepare(input);
        simple.prepare(input);
        bytes memory rows = moved.loadRows(input);
        require(keccak256(rows) == keccak256(prior.loadRows()));
        uint256[4] memory a;
        uint256[4] memory b;
        uint256[4] memory c;
        bytes memory perm;
        for (uint64 i; i < 8; ++i) {
            (bytes memory group, bytes memory next) =
                prior.packedCommittee(bytes32(uint256(1)), 280 + i, bytes32(uint256(2)), perm);
            perm = next;
            uint256 all = (uint256(1) << (group.length / 2)) - 1;
            for (uint256 j; j < 4; ++j) {
                uint256 participation = j == 0 ? 0 : j == 1 ? (all / 3) : all;
                uint64 measured = referenceTally(prior, group, participation, a);
                require(measured == Tally.tally(group, participation, simple.loadRows(), b));
                require(measured == Rows.tally(group, participation, rows, c));
                if (j == 0 || j == 3) require(measured == 0);
                require(
                    keccak256(abi.encode(a)) == keccak256(abi.encode(b))
                        && keccak256(abi.encode(a)) == keccak256(abi.encode(c))
                );
            }
        }
        for (uint256 i; i < 4; ++i) {
            require(a[i] == (256 * i < n ? type(uint256).max : 0));
        }
        this.draws(input, a);
    }

    function oldPick(uint256[4] memory a, uint256 rank, bool rosterOrder) external view returns (uint256) {
        return prior.pick(a, rank, rosterOrder);
    }

    function newPick(bytes calldata input, uint256[4] memory a, uint256 rank, bool rosterOrder)
        external
        view
        returns (uint256)
    {
        return moved.pick(moved.loadRows(input), a, rank, rosterOrder);
    }

    function draws(bytes calldata input, uint256[4] memory a) external view {
        for (uint256 i; i < 2; ++i) {
            for (uint256 j; j < 3; ++j) {
                uint256 rank = j == 0 ? 0 : j == 1 ? prior.w / 2 : prior.w - 1;
                require(this.oldPick(a, rank, i == 1) == this.newPick(input, a, rank, i == 1));
            }
        }
    }

    function testCommitteeCoverage() external {
        this.compare(vector().rows);
    }

    function verify(bytes calldata input) external view returns (bytes memory) {
        return moved.loadRows(input);
    }

    function testChangedRowsAndSize() external {
        bytes memory input = vector().rows;
        bytes32 expected = keccak256(input);
        require(keccak256(this.verify(input)) == expected);
        input[input.length - 1] ^= bytes1(uint8(1));
        vm.expectRevert(Rows.WrongRoster.selector);
        this.verify(input);
        vm.expectRevert(Rows.WrongRoster.selector);
        this.verify(hex"01");
        require(keccak256(this.verify(vector().rows)) == expected);
    }

    function testNonContiguousAndRepeated() external {
        this.manual(vector().rows);
    }

    function manual(bytes calldata supplied) external {
        prior.prepare(supplied);
        bytes memory rows = moved.loadRows(supplied);
        bytes memory positions = abi.encodePacked(uint16(0), uint16(n - 1), uint16(255), uint16(0), uint16(31));
        uint256[4] memory priorSeen;
        uint256[4] memory current;
        priorSeen[0] = current[0] = 1;
        uint64 weight = referenceTally(prior, positions, 31, priorSeen);
        require(Rows.tally(positions, 31, rows, current) == weight);
        require(keccak256(abi.encode(priorSeen)) == keccak256(abi.encode(current)));
        require(Rows.tally(positions, 31, rows, current) == 0);
    }

    function testMixedFlagsAndZero() external pure {
        // Pure tally vectors complement the signed all-active list.
        bytes memory rows = new bytes(6 * 9 + 32);
        assembly ("memory-safe") { mstore(rows, 54) }
        for (uint256 i; i < 6; ++i) {
            rows[9 * i + 7] = bytes1(uint8(i == 2 ? 0 : i + 1));
            rows[9 * i + 8] = bytes1(uint8(i % 3));
        }
        uint256[4] memory seen;
        bytes memory group = hex"000000010002000300040005";
        require(Rows.tally(group, 63, rows, seen) == 6 && seen[0] == 63);
        require(Rows.tally(group, 63, rows, seen) == 0);
        require(Rows.sum(rows, seen, true) == 6 && Rows.sum(rows, seen, false) == 18);
    }

    function testMaxWeight() external pure {
        bytes memory rows = new bytes(9 + 32);
        for (uint256 i; i < 8; ++i) {
            rows[i] = 0xff;
        }
        rows[8] = 0x02;
        assembly ("memory-safe") {
            mstore(rows, 9)
        }
        uint256[4] memory seen;
        require(Rows.tally(hex"00000000", 3, rows, seen) == type(uint64).max && seen[0] == 1);
    }

    function invalid(bytes calldata supplied, uint16 index, uint256 mask) external view {
        uint256[4] memory seen;
        Rows.tally(abi.encodePacked(index), mask, moved.loadRows(supplied), seen);
    }

    function testInvalidSlotAndMask() external {
        bytes memory input = vector().rows;
        vm.expectRevert(Rows.WrongRoster.selector);
        this.invalid(input, n, 1);
        vm.expectRevert(Rows.WrongRoster.selector);
        this.invalid(input, n - 1, 2);
    }
}

contract Size256 is TallyCheck {
    constructor() TallyCheck(256) {}
}

contract Size1024 is TallyCheck {
    constructor() TallyCheck(1024) {}
}
