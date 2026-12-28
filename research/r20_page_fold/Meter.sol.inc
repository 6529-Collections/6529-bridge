// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {R20Roster} from "./r19/native/R20Roster.sol";

/// List-opening tests only. No authorization or checkpoint interface.
contract Meter {
    R20Roster.Book internal book;
    mapping(uint32 => R20Roster.Day) internal rosters;
    mapping(uint32 => bytes32) internal expected;

    constructor(uint32 start, bytes32[] memory roots) {
        require(block.chainid == 31337);
        for (uint32 i; i < roots.length; ++i) {
            expected[start+i] = roots[i];
        }
    }

    function stage(bytes calldata payload) external returns (address) {
        return R20Roster.stage(book, payload);
    }

    function register(bytes calldata pairs, bytes calldata order) external returns (address) {
        return R20Roster.register(book, pairs, order);
    }

    function install(uint32 day, bytes32 pairs, bytes calldata rows) external {
        R20Roster.install(rosters[day], day, expected[day], pairs, rows, book);
    }
}
