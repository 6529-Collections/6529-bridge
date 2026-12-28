// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {UnitRoster} from "../../test/r19/scale/UnitRoster.sol";
import {PageVote} from "../scale_points/PageVote.sol";

/// Same fresh(bytes32,bytes32,uint32) ABI as UnitFactory. Only the consumer
/// with this factory's independently pinned runtime can use this variant.
contract PointFactory {
    error NotLocal();

    constructor() {
        if (block.chainid != 31337) revert NotLocal();
    }

    function fresh(bytes32 network, bytes32 root, uint32 size) external returns (UnitRoster roster, PageVote votes) {
        roster = new UnitRoster(network, root, size);
        votes = new PageVote(address(roster));
    }
}
