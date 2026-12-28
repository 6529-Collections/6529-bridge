// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "./ICheckpoints.sol";
import {StateProof} from "./StateProof.sol";

/// @notice Read-only Rule Set 19 identity facts. The application authenticates
/// the wallet, chooses eligible statuses and requires a present rating before
/// comparing a threshold. A binding alone confers no authority.
contract IdentityReader {
    error WrongSnapshot();
    error StaleSnapshot();
    error InvalidScope();
    error InvalidRecord();

    ICheckpoints public immutable checkpoints;
    bytes32 public immutable network;

    struct Proofs {
        bytes binding;
        bytes principal;
        bytes rating;
    }

    struct Result {
        bytes32 blockRoot;
        uint64 height;
        uint64 sourceTime; // Unix seconds, rounded down from native milliseconds
        bytes32 principal;
        uint8 status; // 1 ACTIVE, 2 HELD, 3 MERGING, 4 MERGED
        bool bound;
        bool present; // A stored zero has present=true. Absence never supplies a score.
        int128 total;
        uint64 count; // Ratings. REP ALL can include multiple categories from one rater.
        uint32 ruleVersion;
        uint32 boundCycle; // When this binding was formed, not a TDH export cycle
        uint8 kind;
    }

    constructor(ICheckpoints checkpoints_, bytes32 network_) {
        checkpoints = checkpoints_;
        network = network_;
    }

    /// @notice Read the exact accepted snapshot, without an age limit.
    /// @dev NIC uses matter 2 and category zero. REP uses matter 1 and
    /// a specific category or all ones for the aggregate.
    function historical(
        bytes32 blockRoot,
        uint64 height,
        address wallet,
        uint8 matter,
        bytes32 category,
        Proofs calldata proofs
    ) public view returns (Result memory result) {
        if (!(matter == 2 && category == 0 || matter == 1 && category != 0)) revert InvalidScope();
        (bytes32 id,, uint64 acceptedHeight, uint64 sourceTime,) = checkpoints.checkpoint(blockRoot);
        if (id != network || acceptedHeight != height) revert WrongSnapshot();

        bytes calldata binding = StateProof.verify(blockRoot, abi.encodePacked(hex"0102", wallet), proofs.binding);
        // StateFields carry their own time and height. Fail closed on a lagged
        // commitment, a different rule set or inconsistent checkpoint metadata.
        bytes calldata fields = proofs.binding[38:90];
        result.ruleVersion = uint32(bytes4(fields[32:36]));
        if (
            bytes32(fields[:32]) != network || result.ruleVersion != 19 || uint64(bytes8(fields[36:44])) != height
                || uint64(bytes8(fields[44:52])) / 1000 != sourceTime
        ) revert WrongSnapshot();
        result.blockRoot = blockRoot;
        result.height = height;
        result.sourceTime = sourceTime;
        if (binding.length == 0) {
            if (proofs.principal.length != 0 || proofs.rating.length != 0) revert InvalidRecord();
            return result;
        }
        if (binding.length != 74 || bytes2(binding[2:4]) != 0x0001) revert InvalidRecord();
        result.bound = true;
        result.principal = bytes32(binding[4:36]);
        result.boundCycle = uint32(bytes4(binding[69:73]));
        bytes calldata principal =
            StateProof.verify(blockRoot, abi.encodePacked(hex"0101", result.principal), proofs.principal);
        (result.kind, result.status) = _principal(principal);

        bytes memory key = abi.encodePacked(hex"070401", result.principal, matter, category);
        bytes calldata rating = StateProof.verify(blockRoot, key, proofs.rating);
        if (rating.length == 0) return result;
        if (rating.length != 28 || bytes2(rating[2:4]) != 0x0001) revert InvalidRecord();
        result.present = true;
        result.total = int128(uint128(bytes16(rating[4:20])));
        result.count = uint64(bytes8(rating[20:28]));
    }

    /// @notice Read the latest accepted state with a caller-specified, inclusive
    /// maximum source age in seconds. Acceptance time cannot refresh an old block.
    function current(
        bytes32 blockRoot,
        uint64 height,
        address wallet,
        uint8 matter,
        bytes32 category,
        Proofs calldata proofs,
        uint64 maxAge
    ) external view returns (Result memory result) {
        if (blockRoot != checkpoints.latest(network)) revert WrongSnapshot();
        result = historical(blockRoot, height, wallet, matter, category, proofs);
        if (maxAge == 0 || result.sourceTime > block.timestamp || block.timestamp - result.sourceTime > maxAge) {
            revert StaleSnapshot();
        }
    }

    // PrincipalValue1 and PrincipalValue2 share a prefix and a variable tail.
    // Only the kind and status are interpreted. Validator execution owns handle semantics.
    function _principal(bytes calldata value) private pure returns (uint8 kind, uint8 status) {
        if (value.length < 60) revert InvalidRecord();
        uint16 version = uint16(bytes2(value[2:4]));
        kind = uint8(value[4]);
        status = uint8(value[5]);
        if (kind < 1 || kind > 2 || status < 1 || status > 4) revert InvalidRecord();
        uint256 handleSize = uint32(bytes4(value[34:38]));
        if (handleSize > 15 || value.length < 60 + handleSize) revert InvalidRecord();
        // Skip nonce floor, session keys, grants, wallets and reconcile day.
        uint256 offset = 38 + handleSize + 17;
        uint8 merged = uint8(value[offset++]);
        if (merged == 1) {
            if (value.length < offset + 36 || bytes32(value[offset:offset + 32]) == 0) revert InvalidRecord();
            offset += 32;
        } else if (merged != 0) {
            revert InvalidRecord();
        }
        uint256 aliases = uint32(bytes4(value[offset:offset + 4]));
        if (aliases > 8) revert InvalidRecord();
        offset += 4 + 32 * aliases;
        if (version == 2) {
            if (value.length != offset + 1) revert InvalidRecord();
            uint8 flags = uint8(value[offset++]);
            if (flags == 0 || flags > 3) revert InvalidRecord();
        } else if (version != 1) {
            revert InvalidRecord();
        }
        if (offset != value.length) revert InvalidRecord();
    }
}
