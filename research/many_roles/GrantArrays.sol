// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// Inert candidate fragments. Storage and publication never authorize a grant.
contract Candidate {
    constructor(bytes memory data) {
        bytes memory code = bytes.concat(hex"00", data);
        assembly ("memory-safe") {
            return(add(code, 32), mload(code))
        }
    }
}

/// Collect flat native array preimages from immutable, content-addressed chunks.
/// There is no chosen sender, sequence lock or active candidate to replace.
abstract contract GrantArrays {
    error WrongChunk();

    event Published(bytes32 indexed digest, address location);

    uint256 private constant GROUP = 300;
    mapping(bytes32 => address) public chunks;

    function _publish(bytes calldata data) internal {
        if (
            data.length == 0 || data.length > GROUP * 64 || data.length % 64 != 0 || msg.data.length > 125000
                || block.chainid != 31337
        ) revert WrongChunk();
        bytes32 digest = keccak256(data);
        if (chunks[digest] != address(0)) revert WrongChunk();
        address location = address(new Candidate(data));
        chunks[digest] = location;
        emit Published(digest, location);
    }

    function _read(bytes32[] calldata digests, uint256 count)
        internal
        view
        returns (bytes32[] memory rows, bytes32[] memory heads)
    {
        if (digests.length != (count + GROUP - 1) / GROUP) revert WrongChunk();
        rows = new bytes32[](count);
        heads = new bytes32[](count);
        for (uint256 i; i < digests.length; ++i) {
            address data = chunks[digests[i]];
            uint256 start = GROUP * i;
            uint256 width = count - start < GROUP ? count - start : GROUP;
            uint256 size = width * 32;
            if (data.code.length != 1 + 2 * size) revert WrongChunk();
            // The two arrays are disjoint, and start + width never exceeds count.
            uint256 dest = 32 + 32 * start;
            assembly ("memory-safe") {
                extcodecopy(data, add(rows, dest), 1, size)
                extcodecopy(data, add(heads, dest), add(1, size), size)
            }
        }
    }
}
