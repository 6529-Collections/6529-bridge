// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Burst, IPaths} from "../indexed/Burst.sol";
import {RosterLite} from "../indexed/RosterLite.sol";
import {Trial} from "../indexed/Trial.sol";

/// Slot zero is part of the external fact format. Use only on a fresh deployment.
abstract contract DeliveryBook {
    mapping(bytes32 => bytes32) public delivered;

    event Delivered(bytes32 indexed statement, bytes32 indexed output, address indexed courier, uint64 deliveredAt);
}

/// Offline experiment. The original direct route stays open and earns no reward.
contract NativeGate is DeliveryBook, Burst {
    constructor(RosterLite s, Trial n, IPaths p) Burst(s, n, p) {}

    function confirmPaid(bytes calldata report, bytes calldata proof) external {
        // Hash an ABI encoding in temporary memory before the verifier uses the same space.
        bytes32 output;
        assembly ("memory-safe") {
            let p := mload(0x40)
            let a := and(add(report.length, 31), not(31))
            let b := and(add(proof.length, 31), not(31))
            mstore(p, 64)
            mstore(add(p, 32), add(96, a))
            mstore(add(p, 64), report.length)
            let r := add(p, 96)
            mstore(add(r, report.length), 0)
            calldatacopy(r, report.offset, report.length)
            let q := add(r, a)
            mstore(q, proof.length)
            mstore(add(add(q, 32), proof.length), 0)
            calldatacopy(add(q, 32), proof.offset, proof.length)
            output := keccak256(p, add(128, add(a, b)))
        }
        confirm(report, proof);
        bytes32 id = accepted;
        if (id == bytes32(0) || delivered[id] != 0) revert Mismatch();
        uint64 stamp = uint64(block.timestamp);
        delivered[id] = keccak256(abi.encode(output, msg.sender, stamp));
        emit Delivered(id, output, msg.sender, stamp);
    }
}
