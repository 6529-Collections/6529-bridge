// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeFinality} from "./NativeFinality.sol";
import {Outbox} from "./Outbox.sol";
import {SLH} from "./SLH.sol";

struct ActionProof {
    uint64 epoch;
    uint32 count;
    uint64 nonce;
    uint64 deadline;
    bytes32 id;
    bytes32[] messages;
    bytes32[] decisions;
    bytes registry;
    uint64 controlNonce;
    bytes signature;
}

/// Open both the message and its decision ID at the same list position.
contract NativeInbox is NativeFinality {
    bytes internal constant TAG = "6529.PQAuthorityState.SLH-DSA-SHA2-128s.v1";
    error BadRegistry();
    error BadDecision();
    error BadAuthorization();

    constructor(Anchor memory a, bytes32 initialTip)
        NativeFinality(
            a,
            initialTip,
            keccak256(abi.encode(keccak256("6529.EthereumExecution.v2"), a.network, block.chainid, a.adapter))
        )
    {}

    function u64(bytes calldata data, uint256 offset) private pure returns (uint64) {
        return uint64(bytes8(data[offset:offset + 8]));
    }

    function skipKeys(bytes calldata data, uint256 offset) private pure returns (uint256) {
        uint256 n = u64(data, offset + 104);
        if (n > 64) revert BadRegistry();
        return offset + 112 + n * 64;
    }

    /// Open the active control key in a registry preimage authenticated by
    /// the signed transition. Skip pending grants and validator keys.
    function control(bytes calldata data, bytes32 expected, uint32 day, uint64 nonce)
        private
        view
        returns (bytes32 key, bytes32 previous)
    {
        uint256 offset = TAG.length;
        if (
            data.length > 131072 || sha256(data) != expected || keccak256(data[:offset]) != keccak256(TAG)
                || bytes32(data[offset:offset + 32]) != network || uint32(bytes4(data[offset + 36:offset + 40])) != day
        ) revert BadRegistry();
        uint256 n = u64(data, offset + 40);
        offset += 48;
        if (n > 512) revert BadRegistry();
        for (uint256 i; i < n; ++i) {
            if (bytes32(data[offset:offset + 32]) == issuer) {
                if (nonce == 0 || nonce > u64(data, offset + 32)) revert BadRegistry();
                key = bytes32(data[offset + 72:offset + 104]);
                previous = bytes32(data[offset + 104:offset + 136]);
                if (key == 0) revert BadRegistry();
                return (key, previous);
            }
            offset = skipKeys(data, offset + 40);
            uint8 pending = uint8(data[offset++]);
            if (pending > 1) revert BadRegistry();
            if (pending == 1) offset = skipKeys(data, offset);
        }
        revert BadRegistry();
    }

    /// Verification has no side effects. The account enforces expiry and single use.
    function verify(ActionProof calldata proof, bytes32 payloadHash) external view returns (bytes32 leaf) {
        if (block.chainid != destination) revert WrongChain();
        Checkpoint memory snap = checkpoints[proof.epoch];
        if (
            snap.root == 0 || proof.count > 64 || proof.nonce == 0 || proof.nonce > proof.count || proof.id == 0
                || proof.deadline == 0
        ) revert BadDecision();
        uint256 i = proof.nonce - 1;
        leaf = keccak256(
            abi.encode(keccak256("6529.bridge.message.v1"), domain, adapter, proof.nonce, proof.deadline, payloadHash)
        );
        if (Outbox.open(leaf, i, proof.count, proof.messages) != snap.root) revert BadDecision();
        bytes32 ids = Outbox.openClass(keccak256("6529.PQDecisions.v1"), proof.id, i, proof.count, proof.decisions);
        if (keccak256(abi.encode(keccak256("6529.PQOutbox.v1"), snap.root, ids)) != snap.commitment) {
            revert BadDecision();
        }
        bytes32 operation = keccak256(abi.encode(keccak256("6529.PQDecision.v1"), policy, proof.id, leaf));
        uint32 day = uint32(start / DAY + proof.epoch / 4);
        (bytes32 key, bytes32 previous) = control(proof.registry, snap.registry, day, proof.controlNonce);
        bytes32 digest = sha256(
            abi.encodePacked(
                "6529.PQControl.SLH-DSA-SHA2-128s.v1", network, issuer, day, previous, proof.controlNonce, operation
            )
        );
        if (!SLH.verify(key, digest, proof.signature)) revert BadAuthorization();
    }
}
