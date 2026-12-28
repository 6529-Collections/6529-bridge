// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

struct Message {
    address adapter;
    uint64 nonce;
    uint64 deadline;
    bytes32 payloadHash;
}

struct Proof {
    uint64 height;
    uint32 index;
    bytes32[] siblings;
}

interface IBridge {
    function depositsOpen() external view returns (bool);
    function consume(Message calldata m, Proof calldata p) external;
    function domain() external view returns (bytes32);
}
