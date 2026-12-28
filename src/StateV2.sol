// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// Typed representation of the validator's 18-word commitment including its tag.
/// The encoding alone supplies no authority. It is covered by the source vote.
struct StateFields {
    bytes32 networkId;
    uint32 ruleVersion;
    uint64 height;
    uint64 nativeTime;
    uint64 epoch;
    bytes32 appStateRoot;
    bytes32 registrationRoot;
    bytes32 tdhAccountingRoot;
    bytes32 tdhExportHash;
    bytes32 tdhExportAcc;
    bytes32 ethInputRoot;
    bytes32 rosterRoot;
    bytes32 nextRosterRoot;
    uint64 nextRosterHeight;
    bytes32 outboxRoot;
    bytes32 txHistoryAcc;
    bytes32 ruleScheduleRoot;
}

library StateV2 {
    function hash(StateFields memory fields) internal pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.State.v2"), fields));
    }
}
