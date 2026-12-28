// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

interface IContinuation {
    function accepted() external view returns (bytes32);
    function confirm(bytes calldata report, bytes calldata proof) external;
}

/// Local delivery receipt for a source-side auction. The gate is the only verifier.
/// No funds, fee logic, bidder list or administrative authority on Ethereum.
contract Publication {
    error Route();

    mapping(bytes32 => bytes32) public delivered;
    IContinuation public immutable gate;
    bytes32 public immutable runtime;

    event Delivered(bytes32 indexed statement, bytes32 indexed output, address indexed courier, uint64 deliveredAt);

    constructor(IContinuation verifier) {
        if (block.chainid != 31337 || address(verifier).code.length == 0) revert Route();
        gate = verifier;
        runtime = address(verifier).codehash;
    }

    function confirm(bytes calldata report, bytes calldata proof) external {
        if (block.chainid != 31337 || address(gate).codehash != runtime) revert Route();
        // Encode once for both the call and the native output commitment.
        bytes memory packet = abi.encodeCall(IContinuation.confirm, (report, proof));
        bytes32 output;
        assembly ("memory-safe") {
            output := keccak256(add(packet, 36), sub(mload(packet), 4))
        }
        (bool ok, bytes memory reason) = address(gate).call(packet);
        if (!ok) {
            assembly ("memory-safe") {
                revert(add(reason, 32), mload(reason))
            }
        }
        bytes32 statement = gate.accepted();
        if (statement == 0 || delivered[statement] != 0) revert Route();
        uint64 stamp = uint64(block.timestamp);
        delivered[statement] = keccak256(abi.encode(output, msg.sender, stamp));
        emit Delivered(statement, output, msg.sender, stamp);
    }
}
