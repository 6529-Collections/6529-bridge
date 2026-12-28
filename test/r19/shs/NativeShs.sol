// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ITrialXmss, TrialXmss} from "../sepolia/SynchronizedStanding.sol";

/// Check a single leanXMSS signature on the local chain. The caller must
/// derive the key, 40-byte message and leaf from the authenticated native
/// roster and duty rules. Success alone establishes no state or finality.
contract NativeShs {
    error WrongEncoding();
    error WrongLeaf();
    error InvalidSignature();

    ITrialXmss public immutable verifier;

    constructor(bytes memory creation) {
        verifier = TrialXmss.deploy(creation);
    }

    function verify(bytes calldata key, bytes calldata expectedMessage, uint32 expectedLeaf, bytes calldata signature)
        external
        view
        returns (bool)
    {
        TrialXmss.check(verifier);
        if (key.length != 40 || expectedMessage.length != 40 || signature.length != 2264) revert WrongEncoding();
        if (uint32(bytes4(signature[:4])) != expectedLeaf) revert WrongLeaf();
        if (!verifier.verify(key, expectedMessage, signature)) revert InvalidSignature();
        return true;
    }
}
