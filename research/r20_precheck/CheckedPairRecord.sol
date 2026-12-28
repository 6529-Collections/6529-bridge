// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../src/r19/StateProof.sol";
import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {Observation} from "../r20/FinalizedArchive.sol";
import {RecordPolicy} from "../r20/RecordPolicy.sol";
import {RecordReceiver} from "../r20/RecordReceiver.sol";
import {PairDelivery} from "../r20_reuse/PairDelivery.sol";
import {PairRecord} from "../r20_reuse/PairRecord.sol";

/// Optional PairRecord variant for the local V24 trial. Checking the
/// submitter's proposed root early can only reject inconsistent requests.
/// The unmodified receiver must authorize the effect from the accepted root.
contract CheckedPairRecord {
    PairDelivery public immutable delivery;
    RecordReceiver public immutable receiver;

    constructor(PairDelivery update, RecordReceiver app) {
        if (
            block.chainid != 31337 || address(update.archive()) != address(app.archive())
                || update.runtime() != app.archiveCode() || update.bootstrap() != app.bootstrap()
                || app.verifierVersion() != 24
        ) revert PairRecord.WrongSetup();
        delivery = update;
        receiver = app;
    }

    function publish(
        PairDelivery.Request calldata request,
        Observation calldata o,
        bytes32 proposalId,
        bytes32 payload,
        bytes calldata proof
    ) external returns (bytes32) {
        if (o.selected.blockRoot != request.selected || proposalId == 0 || payload == 0) {
            revert PairRecord.WrongRecord();
        }

        // Check the candidate proof against the claimed root. It has no
        // authority here, even when its event, payload and time all match.
        bytes memory key = abi.encodePacked(hex"1608", receiver.eventId(proposalId));
        bytes calldata v = StateProof.verify(request.selected, key, proof);
        if (
            v.length != 280 || bytes4(v[:4]) != 0x16080001 || bytes32(v[68:100]) != proposalId
                || bytes32(v[224:256]) != keccak256(abi.encodePacked(payload))
        ) revert RecordPolicy.WrongAction();
        uint256 nowMs = block.timestamp * 1000;
        if (
            o.selected.nativeTimeMs > nowMs || nowMs < uint64(bytes8(v[264:272])) || nowMs >= uint64(bytes8(v[272:280]))
        ) revert RecordPolicy.NotUsable();

        FinalizedState memory published = delivery.deliver(request);
        if (keccak256(abi.encode(published)) != keccak256(abi.encode(o.selected))) revert PairRecord.WrongRecord();
        return receiver.consume(o, proposalId, payload, proof);
    }
}
