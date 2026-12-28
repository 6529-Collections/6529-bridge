// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {FinalizedArchive, Observation} from "../../research/r20/FinalizedArchive.sol";

/// Test substitute for the signed-history reader. Its entire example
/// sequence is chosen at deployment. It does not prove native finality.
contract FixedHistory is FinalizedArchive {
    error UnexpectedInput();

    bytes32 public immutable bootstrap;
    bytes32[] private expected;
    uint256 public cursor;
    bytes32 public immutable prefix;

    constructor(bytes32 inputs, bytes32[] memory samples) {
        if (block.chainid != 31337 || samples.length == 0 || inputs == 0) revert UnexpectedInput();
        bootstrap = keccak256(abi.encode(keccak256("6529.FixedHistory.Test.v1"), inputs, samples));
        prefix = inputs;
        expected = samples;
    }

    function effectiveRule(uint64 slot) external view returns (uint32, bytes32) {
        if (slot != 264 && slot != 552) revert UnexpectedInput();
        return (20, prefix);
    }

    FinalizedState private head;

    function next(Observation calldata point) external {
        _next(point);
    }

    function latest() external view returns (FinalizedState memory) {
        return head;
    }

    function advance(bytes calldata data) external returns (FinalizedState memory) {
        if (data.length != 480) revert UnexpectedInput();
        Observation memory row = abi.decode(data, (Observation));
        _next(row);
        return head;
    }

    function _next(Observation memory point) private {
        if (cursor == expected.length || expected[cursor] != keccak256(abi.encode(point))) revert UnexpectedInput();
        ++cursor;
        _remember(point);
        head = point.selected;
    }
}
