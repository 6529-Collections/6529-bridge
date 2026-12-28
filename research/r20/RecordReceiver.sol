// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState, IStateBridge} from "../../test/r19/state/IStateBridge.sol";
import {Observation, PinnedReader} from "./FinalizedArchive.sol";

import {RecordPolicy} from "./RecordPolicy.sol";

/// Local 31337 example. The only effect is to save a nonzero 32-byte
/// record once. No ETH, arbitrary calls, outbox consumption or receipts.
contract RecordReceiver is PinnedReader, RecordPolicy {
    constructor(Origin memory origin) PinnedReader(origin) {}

    function eventId(bytes32 proposalId) public view returns (bytes32) {
        return _eventId(network, proposalId);
    }

    function _authorize(Observation calldata o, bytes32 proposalId, bytes32 payload, bytes calldata proof)
        private
        view
        returns (bytes32 id)
    {
        if (proposalId == 0 || payload == 0) revert WrongAction();
        id = eventId(proposalId);
        bytes calldata v = _open(o, abi.encodePacked(hex"1608", id), proof);
        _checkRecord(network, o.selected.nativeTimeMs, proposalId, payload, v);
    }

    /// Read-only authorization can be examined again after delivery.
    function inspect(Observation calldata o, bytes32 proposalId, bytes32 payload, bytes calldata proof)
        external
        view
        returns (bytes32 id, bool used)
    {
        id = _authorize(o, proposalId, payload, proof);
        used = records[id] != 0;
    }

    /// The optional compact path publishes the same state for every
    /// application. A failed action rolls the advancement back. Any other
    /// caller can still advance through the pinned verifier directly.
    function advanceAndConsume(
        bytes calldata evidence,
        Observation calldata o,
        bytes32 proposalId,
        bytes32 payload,
        bytes calldata proof
    ) external returns (bytes32 id) {
        if (block.chainid != 31337 || address(archive).codehash != archiveCode || archive.bootstrap() != bootstrap) {
            revert WrongOrigin();
        }
        IStateBridge bridge = IStateBridge(address(archive));
        FinalizedState memory fresh = bridge.advance(evidence);
        bytes32 expected = keccak256(abi.encode(o.selected));
        if (keccak256(abi.encode(fresh)) != expected || keccak256(abi.encode(bridge.latest())) != expected) {
            revert WrongCheckpoint();
        }
        return consume(o, proposalId, payload, proof);
    }

    function consume(Observation calldata o, bytes32 proposalId, bytes32 payload, bytes calldata proof)
        public
        returns (bytes32 id)
    {
        id = _authorize(o, proposalId, payload, proof);
        _record(id, proposalId, o.selected.blockRoot, payload);
    }
}
