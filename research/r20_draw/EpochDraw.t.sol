// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Weighted} from "./EpochDraw.sol";

contract EpochDrawTest {
    function check(bytes memory order, bytes32[] memory accounts) external pure {
        Weighted.verify(order, accounts);
    }

    function backup(bytes memory rows, bytes32[] memory accounts) external pure returns (uint256) {
        return Weighted.backup(rows, accounts, 0, 0);
    }

    function accounts4() private pure returns (bytes32[] memory a) {
        a = new bytes32[](4);
        a[0] = bytes32(uint256(3));
        a[1] = bytes32(uint256(1));
        a[2] = a[0];
        a[3] = bytes32(uint256(2));
    }

    function testStableOrderRejectsTiesDuplicatesAndMissingIndices() public view {
        bytes32[] memory a = accounts4();
        Weighted.verify(hex"0001000300000002", a);
        bytes[6] memory bad = [
            bytes(hex"0001000300020000"),
            bytes(hex"0001000300000000"),
            bytes(hex"000100030000"),
            bytes(hex"0001000300000004"),
            bytes(hex"000100030000000200"),
            bytes(hex"0000000100020003")
        ];
        for (uint256 i; i < bad.length; ++i) {
            try this.check(bad[i], a) {
                revert();
            } catch (bytes memory err) {
                require(bytes4(err) == Weighted.InvalidOrder.selector);
            }
        }
    }

    function testEntireAccountExcluded() public view {
        bytes32[] memory a = accounts4();
        bytes memory rows =
            abi.encodePacked(uint64(10), hex"02", uint64(1), hex"02", uint64(10), hex"02", uint64(2), hex"02");
        for (uint256 i; i < 6; ++i) {
            require(Weighted.backup(rows, a, 0, i) == (i % 3 == 0 ? 1 : 3));
            require(Weighted.backup(rows, a, 2, i) == (i % 3 == 0 ? 1 : 3));
        }
        a[1] = a[3] = a[0];
        try this.backup(rows, a) returns (uint256) {
            revert();
        } catch (bytes memory err) {
            require(bytes4(err) == Weighted.NoSelection.selector);
        }
    }

    function testIntervalsAtEveryBoundary() public pure {
        bytes memory rows =
            abi.encodePacked(uint64(2), hex"02", uint64(0), hex"02", uint64(4), hex"02", uint64(1), hex"02");
        uint256[] memory sums = Weighted.cumulative(rows, 4);
        uint256[8] memory ranks = [uint256(6), 5, 4, 3, 2, 2, 1, 0];
        uint256[8] memory merged = Weighted.merge(rows, 4, ranks);
        for (uint256 i; i < 8; ++i) {
            require(merged[i] == Weighted.linear(rows, 4, ranks[i]));
        }
        bytes memory order = hex"0001000300000002";
        Weighted.verify(order, accounts4());
        for (uint256 r; r < 7; ++r) {
            uint256 key = r < 2 ? 0 : (r < 6 ? 2 : 3);
            require(Weighted.linear(rows, 4, r) == key && Weighted.upper(sums, r) == key);
            require(Weighted.roster(order, rows, r) == (r == 0 ? 3 : (r < 3 ? 0 : 2)));
        }
    }
}
