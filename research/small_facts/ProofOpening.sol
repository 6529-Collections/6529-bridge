// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../src/r19/StateProof.sol";

/// The unchanged library returns a slice of proof. Report its bounds so the
/// reader can select the same bytes without accepting an external record.
contract ProofOpening {
    constructor() {}

    function verify(bytes32 root, bytes calldata key, bytes calldata proof)
        external
        pure
        returns (uint256 start, uint256 length)
    {
        bytes calldata value = StateProof.verify(root, key, proof);
        uint256 first;
        uint256 base;
        assembly ("memory-safe") {
            first := value.offset
            base := proof.offset
        }
        start = first - base;
        length = value.length;
    }
}
