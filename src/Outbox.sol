// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// P28 list shape and F10 outbox class. The local message leaf has its own tag.
/// With an odd number of nodes, the unpaired node advances without hashing.
library Outbox {
    bytes32 internal constant ROOT = keccak256("6529.OutboxRoot.v2");
    bytes32 internal constant NODE = keccak256("6529.MerkleNode.v1");

    function node(bytes32 left, bytes32 right) internal pure returns (bytes32) {
        return keccak256(abi.encode(NODE, left, right));
    }

    /// Consume a scratch array, leaving the top at element zero.
    function fold(bytes32[] memory leaves) internal pure returns (bytes32) {
        uint256 n = leaves.length;
        if (n == 0) return 0;
        while (n > 1) {
            uint256 j;
            for (uint256 i; i < n; i += 2) {
                leaves[j++] = i + 1 == n ? leaves[i] : node(leaves[i], leaves[i + 1]);
            }
            n = j;
        }
        return keccak256(abi.encode(ROOT, leaves.length, leaves[0]));
    }

    function open(bytes32 item, uint256 index, uint32 count, bytes32[] calldata path) internal pure returns (bytes32) {
        return openClass(ROOT, item, index, count, path);
    }

    function openClass(bytes32 rootClass, bytes32 item, uint256 index, uint32 count, bytes32[] calldata path)
        internal
        pure
        returns (bytes32)
    {
        require(index < count, "index");
        uint256 used;
        for (uint256 size = count; size > 1; size = (size + 1) / 2) {
            if ((index ^ 1) < size) {
                require(used < path.length, "depth");
                bytes32 other = path[used++];
                item = (index & 1) == 0 ? node(item, other) : node(other, item);
            }
            index /= 2;
        }
        require(used == path.length, "depth");
        return keccak256(abi.encode(rootClass, count, item));
    }
}
