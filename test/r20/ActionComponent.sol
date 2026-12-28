// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {RecordPolicy} from "../../research/r20/RecordPolicy.sol";
import {StateProof} from "../../src/r19/StateProof.sol";

/// Only the component fixture. Its three native State.v2 preimages have no
/// votes. Pin their roots directly, never emit a finalized observation or
/// expose this test as an IStateBridge implementation.
contract ActionComponent is RecordPolicy {
    error WrongSource();
    bytes32 public immutable network;
    uint32 public immutable rule;
    bytes32 public immutable prior;
    bytes32 public immutable first;
    bytes32 public immutable second;

    constructor(bytes32 source, uint32 version, bytes32 beforeState, bytes32 a, bytes32 b) {
        if (
            block.chainid != 31337 || source == 0 || version != 20 || beforeState == 0 || a == beforeState
                || b == beforeState || a == 0 || b == 0 || a == b
        ) revert WrongSource();
        network = source;
        rule = version;
        prior = beforeState;
        first = a;
        second = b;
    }

    function eventId(bytes32 proposalId) public view returns (bytes32) {
        return _eventId(network, proposalId);
    }

    function _check(bytes32 root, bytes32 proposalId, bytes32 payload, bytes calldata proof)
        private
        view
        returns (bytes32 id)
    {
        if (root != prior && root != first && root != second) revert WrongSource();
        id = eventId(proposalId);
        bytes calldata v = StateProof.verify(root, abi.encodePacked(hex"1608", id), proof);
        if (bytes32(proof[38:70]) != network || uint32(bytes4(proof[70:74])) != rule) revert WrongSource();
        _checkRecord(network, uint64(bytes8(proof[82:90])), proposalId, payload, v);
    }

    function inspect(bytes32 root, bytes32 proposalId, bytes32 payload, bytes calldata proof)
        external
        view
        returns (bytes32 id, bool used)
    {
        id = _check(root, proposalId, payload, proof);
        used = records[id] != 0;
    }

    function consume(bytes32 root, bytes32 proposalId, bytes32 payload, bytes calldata proof)
        external
        returns (bytes32 id)
    {
        id = _check(root, proposalId, payload, proof);
        _record(id, proposalId, root, payload);
    }
}
