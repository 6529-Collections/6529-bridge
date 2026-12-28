// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {UnitRoster} from "./UnitRoster.sol";
import {UnitVote} from "./UnitVote.sol";

/// A new pair for each consumer. No storage, configuration, proxy or
/// administrator. The consumer must check this exact runtime before use.
contract UnitFactory {
    error NotLocal();

    constructor() {
        if (block.chainid != 31337) revert NotLocal();
    }

    function fresh(bytes32 network, bytes32 root, uint32 size) external returns (UnitRoster roster, UnitVote votes) {
        roster = new UnitRoster(network, root, size);
        votes = new UnitVote(address(roster));
    }
}
