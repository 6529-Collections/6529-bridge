// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFields} from "../../src/StateV2.sol";
import {NativeTransaction} from "../../test/r19/state/NativeTransaction.sol";
import {Observation, PinnedReader} from "./FinalizedArchive.sol";

/// Read any accepted checkpoint even after a newer one is published.
/// Both archive variants authenticate an Observation. They do not share
/// the same latest() return type. No transaction IDs or result codes
/// are inferred from permission to perform an outbound action.
contract ArchivedTransaction is PinnedReader {
    constructor(Origin memory origin) PinnedReader(origin) {}

    function transaction(
        Observation calldata o,
        StateFields calldata state,
        bytes calldata ancestry,
        bytes calldata header,
        uint32 index,
        bytes32 id,
        bytes calldata opening
    ) external view returns (NativeTransaction.Outcome memory) {
        _checkObservation(o);
        return NativeTransaction.verify(o.selected, state, ancestry, header, index, id, opening);
    }
}
