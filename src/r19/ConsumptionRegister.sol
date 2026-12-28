// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "./ICheckpoints.sol";
import {Outbox} from "./Outbox.sol";

/// Closed lines require admission for this register from finalized listed
/// records. The local profile covers first contracts only.
interface IOutboxAdmissions {
    function admitted(address register, address line, bytes32 issuer, uint16 kind) external view returns (bool);
}

/// Local Rule Set 19 profile. Zero admissions selects the open CALL/VOID
/// register. A nonzero admissions contract selects the closed asset register.
/// Both use the same checkpoint proof here, including for open consumption.
contract ConsumptionRegister {
    ICheckpoints public immutable checkpoints;
    bytes32 public immutable network;
    IOutboxAdmissions public immutable admissions;
    mapping(address line => mapping(uint64 index => bool)) public consumed;
    uint256 public nextBlock;

    // Role 6 reads a single topic and four words of data.
    event Consumed(address line, uint64 index, bytes32 entryId, address relayer);

    error InvalidConfiguration();
    error WrongDestination();
    error WrongRegister();
    error InvalidEntry();
    error InvalidProof();
    error InvalidTime();
    error NotAdmitted();
    error AlreadyConsumed();
    error TooSoon();

    constructor(ICheckpoints source, bytes32 networkId, IOutboxAdmissions closedLines) {
        if (
            block.chainid != 31337 || address(source).code.length == 0 || networkId == 0
                || (address(closedLines) != address(0) && address(closedLines).code.length == 0)
        ) revert InvalidConfiguration();
        checkpoints = source;
        network = networkId;
        admissions = closedLines;
    }

    /// The line computes payloadHash from its actual instruction and passes
    /// its external caller as relayer. It enforces issuer policy and ordering
    /// and must revert the entire transaction on execution failure.
    function consume(Outbox.Entry calldata e, Outbox.Proof calldata proof, bytes32 payloadHash, address relayer)
        external
        returns (bytes32 id)
    {
        if (block.chainid != 31337) revert WrongDestination();
        if (e.register != address(this)) revert WrongRegister();
        if (e.line != msg.sender || e.dataHash != payloadHash) revert InvalidEntry();
        if (consumed[msg.sender][e.index]) revert AlreadyConsumed();
        bool open = address(admissions) == address(0);
        if (open) {
            if (e.kind != 1 && e.kind != 2) revert WrongRegister();
        } else {
            if (e.kind != 3 && e.kind != 4) revert WrongRegister();
            if (e.issuerKind != 3 || e.seq != 0 || !admissions.admitted(address(this), msg.sender, e.issuer, e.kind)) {
                revert NotAdmitted();
            }
        }

        (bytes32 sourceNetwork, bytes32 outboxRoot,,, uint64 finalAt) = checkpoints.checkpoint(proof.blockRoot);
        id = Outbox.entryId(network, uint64(block.chainid), e);
        if (sourceNetwork != network || outboxRoot == 0 || Outbox.root(id, e.index, proof) != outboxRoot) {
            revert InvalidProof();
        }
        if (
            block.timestamp < e.notBefore || block.timestamp < uint256(finalAt) + e.noticeSec
                || block.timestamp >= e.expiresAt
        ) revert InvalidTime();

        // W5 and W19 pace each register across all its callers.
        if (block.number < nextBlock) revert TooSoon();
        nextBlock = block.number + (open ? 4 : 2);
        consumed[msg.sender][e.index] = true;
        emit Consumed(msg.sender, e.index, id, relayer);
    }
}
