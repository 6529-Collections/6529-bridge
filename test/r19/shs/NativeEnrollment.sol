// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeDuty as D} from "./NativeDuty.sol";

/// @notice Check the native trial's first registration under a finalized old-day block.
/// @dev The local caller derives Anchor and Config from its authenticated prefix.
/// An opening never authenticates its own block. After this check call
/// bindIndexedDay with the returned grant pin and the authorized ordered key IDs.
/// That step preserves key ownership and role assignments across days.
contract NativeEnrollment {
    error WrongAnchor();
    error WrongWindow();
    error WrongRecord();

    struct Anchor {
        bytes32 blockRoot;
        uint64 slot;
        bytes32 schedulePrefix;
        bytes32 nextRoster;
    }

    uint32 private constant DAY = 20747;
    uint64 private constant START = 288;
    uint64 private constant END = 352;
    uint64 private constant T0 = 20746 * 86400000;

    /// StateProof verifies the entire 420-byte CE encoding at proof[38:458].
    /// Use the active rule-1 prefix here. The grant pins the full schedule.
    function _checkFields(Anchor calldata prior, bytes32 network, bytes calldata f) private pure {
        if (
            bytes32(f[:32]) != network || uint32(bytes4(f[32:36])) != 1
                || uint64(bytes8(f[44:52])) != T0 + prior.slot * 300000 || uint64(bytes8(f[52:60])) != prior.slot / 8
                || bytes32(f[284:316]) != prior.nextRoster || uint64(bytes8(f[316:324])) != START
                || bytes32(f[388:420]) != prior.schedulePrefix
        ) revert WrongAnchor();
    }

    /// Version 1 covers eight epochs of the first synthetic SHS day.
    /// The old-day fix starts at slot 264. nextRosterHeight is a slot.
    function verify(
        Anchor calldata prior,
        D.Config calldata config,
        D.Day calldata day,
        bytes32[] calldata heads,
        bytes calldata proof
    ) external pure returns (bytes32 grantPin, bytes32 openingPin, uint64 endExclusive) {
        if (
            prior.blockRoot == 0 || prior.slot < 264 || prior.slot >= START || prior.schedulePrefix == 0
                || prior.nextRoster == 0 || prior.nextRoster != day.rosterRoot
        ) revert WrongAnchor();
        if (
            config.cutoverSlot != START || day.day != DAY || heads.length == 0 || heads.length > type(uint32).max
                || heads.length != day.grants.length
        ) revert WrongWindow();
        bytes calldata value = StateProof.verify(prior.blockRoot, abi.encodePacked(uint16(0x0c28), DAY), proof);
        _checkFields(prior, config.networkId, proof[38:458]);
        if (value.length != 152 || bytes4(value[:4]) != 0x0c280001) revert WrongRecord();

        for (uint256 i; i < heads.length; ++i) {
            D.Grant calldata row = day.grants[i];
            if (row.firstSlot != START || row.slotCount != END - START || heads[i] == 0) revert WrongWindow();
        }
        bytes32 configPin = D.configPin(config);
        grantPin = D.grantPin(configPin, day);
        openingPin =
            keccak256(abi.encode(keccak256("6529.TrialOpenings.v1"), grantPin, START / 8, (END - START) / 8, heads));
        // Compare the complete v1 payload. Widths are fixed and big-endian.
        if (
            bytes32(value[4:36]) != configPin || bytes32(value[36:68]) != prior.nextRoster
                || bytes32(value[68:100]) != grantPin || bytes32(value[100:132]) != openingPin
                || uint32(bytes4(value[132:136])) != heads.length || uint64(bytes8(value[136:144])) != START
                || uint64(bytes8(value[144:152])) != END
        ) revert WrongRecord();
        endExclusive = END;
    }
}
