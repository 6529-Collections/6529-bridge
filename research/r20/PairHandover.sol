// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {BaseHandover} from "./Handover.sol";

/// The new schema binds both the 48-byte compressed key and the 32-byte
/// account at each position. Its accessor is distinct from the v1 table.
contract PairHandover is BaseHandover {
    mapping(uint32 day => bytes32) private byDay;

    constructor(Origin memory origin, uint64 genesis, uint32 slot, uint32 fix)
        BaseHandover(origin, genesis, slot, fix)
    {}

    function schema() public pure override returns (bytes4) {
        return 0x0c290002;
    }

    function _bind(uint32 day, bytes32 value) private {
        bytes32 prior = byDay[day];
        if (value == 0 || (prior != 0 && prior != value)) revert WrongRoster();
        if (prior == 0) byDay[day] = value;
    }

    function _bindRoots(uint32 day, bytes32 oldRoot, bytes32 newRoot) internal override {
        _bind(day - 1, oldRoot);
        _bind(day, newRoot);
    }

    function pairRoots(uint32 day) external view returns (bytes32 previous, bytes32 current) {
        _table(day);
        return (byDay[day - 1], byDay[day]);
    }

    function pairTable(uint32 day)
        external
        view
        returns (bytes32 identitiesHash, bytes32 weightsHash, uint32 count, uint64 w, uint64 x, uint64 f)
    {
        return _table(day);
    }
}
