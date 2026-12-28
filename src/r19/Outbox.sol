// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox as List} from "../Outbox.sol";

/// Rule Set 19 cumulative entries. Only the P28 list shape and root tag
/// are shared with the paired-list replay.
library Outbox {
    bytes32 private constant ENTRY_TAG = keccak256("6529.OutboxEntry.v1");

    // Static ABI fields in the order committed by chain-tx/src/outbox.rs.
    struct Entry {
        uint64 index;
        uint8 issuerKind;
        bytes32 issuer;
        bytes32 policyHash;
        address line;
        uint64 seq;
        uint16 kind;
        bytes32 dataHash;
        uint64 notBefore;
        uint32 noticeSec;
        uint64 expiresAt;
        bytes32 origin;
        address register;
    }

    struct Proof {
        bytes32 blockRoot;
        uint64 count;
        bytes32[] siblings;
    }

    error InvalidCount();

    function entryId(bytes32 network, uint64 destinationChainId, Entry memory entry) internal pure returns (bytes32) {
        return keccak256(abi.encode(ENTRY_TAG, network, destinationChainId, entry));
    }

    /// Zero-based path. Odd last children advance without a sibling.
    function root(bytes32 id, uint64 index, Proof calldata proof) internal pure returns (bytes32) {
        if (proof.count > type(uint32).max || index >= proof.count) revert InvalidCount();
        return List.open(id, index, uint32(proof.count), proof.siblings);
    }
}
