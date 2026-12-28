// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeRelay} from "./NativeRelay.sol";

/// The synthetic 30-second devnet, with one rule activation per UTC day.
/// The external bootstrap pin still authenticates the full starting tuple.
/// This variant fixes the release and genesis, including the native network.
contract ClockRelay is NativeRelay {
    bytes32 private constant PIN = 0xccc208e178bd1c06a1a02bdfb42ec7fe6aacaf58d0f0e2851b67b8f9e6edb427;

    constructor(bytes32 expected, Start memory start) NativeRelay(expected, start) {
        if (
            expected != PIN || start.releaseSha256 != 0x5c1569e4e8aeb896b7b0529bcfa6c7f51ae2126b3ed839062b54c104c93f561f
                || start.state.networkId != 0xa788d2f19a9775a2913fe5615822017bef82634742ba375cad0f7df77599336e
                || start.root != 0x47696553d6ee42637a2a8df6f022a9d814684782d8dcaa68974c84432f51fe06
        ) revert WrongBootstrap();
    }

    function _slotMs() internal pure override returns (uint64) {
        return 30000;
    }

    function _slotsPerDay() internal pure override returns (uint64) {
        return 2880;
    }

    function _slotLimit() internal pure override returns (uint64) {
        return 18 * 2880;
    }

    // Roster fix at 22:00 UTC.
    function _fixSlot() internal pure override returns (uint64) {
        return 2640;
    }

    function _windowEpoch() internal pure override returns (uint64) {
        return 720;
    }
}
