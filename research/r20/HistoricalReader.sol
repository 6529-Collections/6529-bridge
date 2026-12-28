// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Observation, PinnedReader} from "./FinalizedArchive.sol";

/// Opaque typed or application-defined keys. Verified absence is distinct
/// from an unavailable root or malformed state proof. No age policy.
contract HistoricalReader is PinnedReader {
    constructor(Origin memory origin) PinnedReader(origin) {}

    function value(Observation calldata o, bytes calldata key, bytes calldata proof)
        external
        view
        returns (bool member, bytes memory record)
    {
        record = _open(o, key, proof);
        member = record.length != 0;
    }
}
