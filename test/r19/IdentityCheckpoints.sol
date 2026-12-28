// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "../../src/r19/ICheckpoints.sol";

/// Test-only pins. This mock does not verify finality or authenticate an outbox.
contract IdentityCheckpoints is ICheckpoints {
    struct Pin {
        bytes32 network;
        uint64 height;
        uint64 sourceTime;
        uint64 finalAt;
    }

    mapping(bytes32 => Pin) private pins;
    mapping(bytes32 => bytes32) private heads;

    function accept(bytes32 network, bytes32 root, uint64 height, uint64 sourceTime) external {
        require(root != 0 && pins[root].network == 0 && network != 0);
        require(heads[network] == 0 || height > pins[heads[network]].height);
        pins[root] = Pin(network, height, sourceTime, uint64(block.timestamp));
        heads[network] = root;
    }

    function latest(bytes32 network) external view returns (bytes32 root) {
        root = heads[network];
        require(root != 0);
    }

    function checkpoint(bytes32 root) external view returns (bytes32, bytes32, uint64, uint64, uint64) {
        Pin memory pin = pins[root];
        require(pin.network != 0);
        return (pin.network, bytes32(0), pin.height, pin.sourceTime, pin.finalAt);
    }
}
