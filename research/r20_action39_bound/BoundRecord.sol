// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Observation} from "../r20/FinalizedArchive.sol";
import {RecordReceiver} from "../r20/RecordReceiver.sol";

/// Optional early rejection for a single closed, zero-value simulation.
/// The signed destination and its finality, authorization and replay checks stay unchanged.
contract BoundRecord {
    error WrongDeployment();
    error WrongIntent();
    error OutsideWindow();
    error Delivered();
    error Published();

    RecordReceiver private constant RECEIVER =
        RecordReceiver(address(bytes20(hex"700b6a60ce7eaaea56f065753d8dcb9653dbad35")));
    bytes32 private constant RECEIVER_CODE = 0xa4ca6d910f7eb45ff8e001064bab0a98421e436db49ce8c3669e18e9b198e4dc;
    bytes32 private constant PROPOSAL = 0xfc25ce2bd821c5998b47bffe8edf5d5d69666a1d8a01c3570514db20fb817a5f;
    bytes32 private constant EVENT = 0x79e5bb0a10422ec1f229fd8116a0c5d210cb17a18ef18ec2d79091f40b2285f5;
    bytes32 private constant PAYLOAD_HASH =
        keccak256(hex"0101010101010101010101010101010101010101010101010101010101010101");
    uint64 private constant VALID_FROM_MS = 1794185460123;
    uint64 private constant VALID_UNTIL_MS = 1794444600107;

    function advanceAndConsume(
        bytes calldata evidence,
        Observation calldata o,
        bytes32 proposalId,
        bytes32 payload,
        bytes calldata proof
    ) external returns (bytes32 id) {
        uint256 nowMs = block.timestamp * 1000;
        if (nowMs < VALID_FROM_MS || nowMs >= VALID_UNTIL_MS) revert OutsideWindow();
        if (proposalId != PROPOSAL || keccak256(abi.encodePacked(payload)) != PAYLOAD_HASH) revert WrongIntent();
        if (block.chainid != 31337 || address(RECEIVER).codehash != RECEIVER_CODE) revert WrongDeployment();
        if (RECEIVER.records(EVENT) != 0) revert Delivered();
        if (RECEIVER.archive().observation(o.selected.blockRoot) != 0) revert Published();

        // This is the only path to success. The receiver must open and check the signed record.
        id = RECEIVER.advanceAndConsume(evidence, o, proposalId, payload, proof);
        if (id != EVENT) revert WrongIntent();
    }
}
