// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState} from "../../test/r19/state/IStateBridge.sol";
import {Observation} from "../r20/FinalizedArchive.sol";
import {RecordReceiver} from "../r20/RecordReceiver.sol";
import {PairDelivery} from "./PairDelivery.sol";

/// Optional consumer for the local, pinned pair verifier. Neither the
/// verifier nor the receiver requires this caller. A failed consumption
/// unwinds both the table refresh and the publication in this transaction.
contract PairRecord {
    error WrongSetup();
    error WrongRecord();

    PairDelivery public immutable delivery;
    RecordReceiver public immutable receiver;

    constructor(PairDelivery update, RecordReceiver app) {
        if (
            block.chainid != 31337 || address(update.archive()) != address(app.archive())
                || update.runtime() != app.archiveCode() || update.bootstrap() != app.bootstrap()
                || app.verifierVersion() != 24
        ) revert WrongSetup();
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
        if (o.selected.blockRoot != request.selected || proposalId == 0 || payload == 0) revert WrongRecord();
        FinalizedState memory published = delivery.deliver(request);
        if (keccak256(abi.encode(published)) != keccak256(abi.encode(o.selected))) revert WrongRecord();
        return receiver.consume(o, proposalId, payload, proof);
    }
}
