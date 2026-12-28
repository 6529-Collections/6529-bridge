// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../../src/StateV2.sol";
import {CompactLink} from "./CompactLink.sol";
import {LinkProofs} from "./LinkProofs.sol";

/// The third rule turns on the proposer window after two full days.
contract ClockOpenings is LinkProofs {
    function _thirdRule() internal pure override returns (uint64) {
        return 720;
    }
}

/// Registered synthetic schedule with the standard 30-second slot and
/// eight-slot epoch. The trial still has its own networks and rule dates.
contract ClockLink is CompactLink {
    bytes32 private constant PIN = 0xccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427;
    bytes32 private constant OPENINGS = 0x91629e5c966cd64f0108628acf22e0464d9eb5172798bb9fdb36bf563601ea4e;
    uint64 private constant DAY = 2880;

    constructor(bytes32 expected, Start memory start, Point memory initial, ClockOpenings helper)
        CompactLink(expected, start, initial, helper)
    {
        if (keccak256(abi.encode(start)) != PIN || address(helper).codehash != OPENINGS) revert BadBootstrap();
    }

    function _slotMs() internal pure virtual override returns (uint64) {
        return 30000;
    }

    function _day(uint64 slot) internal pure virtual override returns (uint32) {
        if (slot >= 18 * DAY) revert BadBlock();
        // Bound above by day 20763.
        // forge-lint: disable-next-line(unsafe-typecast)
        return 20746 + uint32(slot / DAY);
    }

    function _fields(StateFields memory s, uint64 slot) internal view virtual override {
        uint32 version = _day(slot) - 20745;
        if (
            s.networkId != network || s.epoch != slot / 8 || s.height > slot || s.nativeTime != T0 + slot * _slotMs()
                || s.rosterRoot == 0 || s.ruleVersion != version || s.ruleScheduleRoot != schedule[version - 1]
        ) revert BadBlock();
        if (slot % DAY < 2640) {
            if (s.nextRosterRoot != 0 || s.nextRosterHeight != 0) revert BadBlock();
        } else if (s.nextRosterRoot == 0 || s.nextRosterHeight != (slot / DAY + 1) * DAY) {
            revert BadBlock();
        }
    }
}
