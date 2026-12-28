// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Observation} from "../r20/FinalizedArchive.sol";
import {ExportView} from "../r20_wallet31/ExportView.sol";
import {StateFields} from "../../src/StateV2.sol";

/// Local wallet qualification for one cycle. No control, identity or asset rights.
contract ExportEligibility {
    error InvalidPolicy();
    error ExpiredExport();
    error BelowMinimum();
    error AlreadyRecorded();
    error UnexpectedPath();
    error DeclaredAgeOutsideLimit();
    error DeclaredTDHBelowMinimum();

    struct Policy {
        uint32 cycle;
        bytes32 rule;
        uint64 minimum;
        uint64 maxBlockAgeMs;
        uint64 maxExportAgeMs;
    }

    event Qualified(bytes32 indexed root, address indexed wallet, uint32 indexed cycle, uint64 walletTDH);

    ExportView public immutable reader;
    bytes32 public immutable readerCode;
    uint32 public immutable cycle;
    bytes32 public immutable rule;
    uint64 public immutable minimum;
    uint64 public immutable maxBlockAgeMs;
    uint64 public immutable maxExportAgeMs;

    mapping(address wallet => bytes32 root) public qualifiedAt;

    constructor(ExportView source, bytes32 runtime, Policy memory policy) {
        if (
            block.chainid != 31337 || address(source).code.length == 0 || address(source).codehash != runtime
                || policy.cycle == 0 || policy.rule == 0 || policy.minimum == 0 || policy.maxBlockAgeMs == 0
                || policy.maxExportAgeMs == 0
        ) revert InvalidPolicy();
        reader = source;
        readerCode = runtime;
        cycle = policy.cycle;
        rule = policy.rule;
        minimum = policy.minimum;
        maxBlockAgeMs = policy.maxBlockAgeMs;
        maxExportAgeMs = policy.maxExportAgeMs;
    }

    function _request(address wallet) private view returns (ExportView.Request memory) {
        if (block.chainid != 31337 || address(reader).codehash != readerCode) revert InvalidPolicy();
        // The campaign fixes the cycle. It can reject an expired window before doing any relay work.
        uint256 boundary = uint256(cycle) * 86_400_000;
        uint256 nowMs = block.timestamp * 1000;
        if (nowMs < boundary || nowMs - boundary > maxExportAgeMs) revert ExpiredExport();
        return ExportView.Request(wallet, cycle, rule, maxBlockAgeMs);
    }

    function _threshold(uint64 sourceMs, ExportView.Standing memory standing) private view returns (uint64) {
        if (sourceMs < uint256(cycle) * 86_400_000) revert ExpiredExport();
        if (standing.walletTDH < minimum) revert BelowMinimum();
        return standing.walletTDH;
    }

    /// Query the threshold at the selected latest checkpoint without changing the record.
    function preview(
        address wallet,
        Observation calldata o,
        StateFields calldata s,
        ExportView.Header calldata h,
        ExportView.Opening calldata p
    ) external view returns (uint64) {
        return _threshold(s.nativeTime, reader.readLatest(_request(wallet), o, s, h, p));
    }

    /// Anyone may relay. The result always names the proven wallet, never the caller.
    /// Supply empty evidence and path when another caller has already published the checkpoint.
    function record(
        bytes calldata evidence,
        bytes calldata path,
        address wallet,
        Observation calldata o,
        StateFields calldata s,
        ExportView.Header calldata h,
        ExportView.Opening calldata p
    ) external returns (uint64 walletTDH) {
        if (qualifiedAt[wallet] != 0) revert AlreadyRecorded();
        ExportView.Request memory q = _request(wallet);
        ExportView.Standing memory standing;
        if (evidence.length == 0) {
            if (path.length != 0) revert UnexpectedPath();
            standing = reader.readLatest(q, o, s, h, p);
        } else {
            // Untrusted declarations can reject costly work. Every success still requires the
            // full publication, the reader's age check and the verified threshold below.
            uint256 nowMs = block.timestamp * 1000;
            if (nowMs < s.nativeTime || nowMs - s.nativeTime > maxBlockAgeMs) revert DeclaredAgeOutsideLimit();
            if (p.standing.walletTDH < minimum) revert DeclaredTDHBelowMinimum();
            standing = reader.catchUpAndRead(evidence, path, q, o, s, h, p);
        }
        walletTDH = _threshold(s.nativeTime, standing);
        qualifiedAt[wallet] = o.selected.blockRoot;
        emit Qualified(o.selected.blockRoot, wallet, cycle, walletTDH);
    }
}
