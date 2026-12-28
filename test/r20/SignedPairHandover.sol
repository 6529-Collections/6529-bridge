// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PairHandover} from "../../research/r20/PairHandover.sol";

/// Only this independently pinned synthetic chain emits a pair plan
/// under rule 1. It is not an eligible Rule 20 application origin.
contract SignedPairHandover is PairHandover {
    constructor(Origin memory source) PairHandover(source, 1792454400000, 300000, 79200000) {
        if (
            bootstrap != 0x863becef94e0e8b0c071e93dfdbb8286001661d497bed28dc1e7522b9138f51a
                || network != 0x363532392d68616e646f7665722d6e61746976652d6c61622d763030322d3031
                || schedule != 0x41e6bc46e722ffad25af19556a35515193db1d56a68b7797d64c98edb313d5a0
                || verifierVersion != 24
        ) revert WrongOrigin();
    }

    function _sourceRule() internal pure override returns (uint32) {
        return 1;
    }
}
