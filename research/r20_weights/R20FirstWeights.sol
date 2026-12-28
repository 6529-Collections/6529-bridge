// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IR20Roots} from "./IR20Roots.sol";
import {R20Weights} from "./R20Weights.sol";

/// Supply only through a pinned predecessor with independently verified key order.
interface IR20LegacyKeys {
    function bootstrap() external view returns (bytes32);
    function keys(uint32 day) external view returns (bytes32 keysHash, uint32 count);
}

contract R20FirstWeights is R20Weights {
    IR20LegacyKeys public immutable predecessor;
    bytes32 public immutable predecessorCode;
    uint32 public immutable legacyDay;

    constructor(
        IR20Roots verified,
        bytes32 expectedBootstrap,
        bytes32 expectedCodeHash,
        IR20LegacyKeys legacy,
        bytes32 legacyCodeHash,
        uint32 priorDay
    ) R20Weights(verified, expectedBootstrap, expectedCodeHash) {
        predecessor = legacy;
        predecessorCode = legacyCodeHash;
        legacyDay = priorDay;
        _bound();
    }

    function _bound() private view {
        if (
            address(predecessor).code.length == 0 || address(predecessor).codehash != predecessorCode
                || predecessor.bootstrap() != bootstrap
        ) revert Unauthenticated();
    }

    function _prior(uint32 day) internal view override returns (bytes32 keys, uint32 count) {
        if (day != legacyDay) return super._prior(day);
        _bound();
        return predecessor.keys(day);
    }
}
