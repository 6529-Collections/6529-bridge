// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateFacts} from "./StateFacts.sol";

/// @notice Optional transport for multiple StateProof v1 paths at the same block.
/// Reconstructs every original proof and delegates verification to the same pinned
/// reader. This saves calldata. The number of state paths verified is unchanged.
contract PackedFacts {
    error BadPacket();
    StateFacts public immutable reader;

    constructor(StateFacts reader_) {
        if (address(reader_).code.length == 0) revert BadPacket();
        reader = reader_;
    }

    function _tree(bytes calldata key) private pure returns (uint8) {
        if (key.length < 2 || key.length > 128) revert BadPacket();
        return key[0] == 0x0c ? 2 : 1;
    }

    /// Reference encoder for off-chain use. Checks framing and shared fields only.
    /// Wire v1 = 01 || common[458] || repeated {count+top[40] on first use
    /// of each tree, u16 big-endian tail length, tail}. Keys retain caller order.
    function pack(bytes[] calldata keys, bytes[] calldata proofs) external pure returns (bytes memory packet) {
        if (keys.length == 0 || proofs.length != keys.length || proofs[0].length < 458) revert BadPacket();
        bytes calldata common = proofs[0][:458];
        if (bytes6(common) != 0x411400010001) revert BadPacket();
        packet = bytes.concat(hex"01", common);
        bytes[3] memory trees;
        for (uint256 i; i < keys.length; ++i) {
            bytes calldata key = keys[i];
            bytes calldata p = proofs[i];
            uint8 tree = _tree(key);
            uint256 offset = 503 + key.length;
            if (
                p.length < offset + 41 || p.length - offset > type(uint16).max
                    || keccak256(p[:458]) != keccak256(common) || uint8(p[458]) != tree
                    || uint32(bytes4(p[499:503])) != key.length || keccak256(p[503:offset]) != keccak256(key)
            ) revert BadPacket();
            if (trees[tree].length == 0) {
                trees[tree] = p[459:499];
                packet = bytes.concat(packet, trees[tree]);
            } else if (keccak256(trees[tree]) != keccak256(p[459:499])) {
                revert BadPacket();
            }
            // The length was bounded above before the conversion.
            packet = bytes.concat(packet, bytes2(uint16(p.length - offset)), p[offset:]);
        }
    }

    function values(bytes32 blockRoot, bytes[] calldata keys, bytes calldata packet)
        external
        view
        returns (bytes[] memory)
    {
        if (keys.length == 0 || packet.length < 499 + keys.length * 43 || packet[0] != 0x01) revert BadPacket();
        bytes[3] memory trees;
        bytes[] memory proofs = new bytes[](keys.length);
        uint256 pos = 459;
        for (uint256 i; i < keys.length; ++i) {
            bytes calldata key = keys[i];
            uint8 tree = _tree(key);
            if (trees[tree].length == 0) {
                if (pos + 40 > packet.length) revert BadPacket();
                trees[tree] = bytes.concat(packet[1:459], bytes1(tree), packet[pos:pos + 40]);
                pos += 40;
            }
            if (pos + 2 > packet.length) revert BadPacket();
            uint256 n = uint16(bytes2(packet[pos:pos + 2]));
            pos += 2;
            if (n < 41 || pos + n > packet.length) revert BadPacket();
            // _tree checked the native 128-byte key bound.
            proofs[i] = abi.encodePacked(trees[tree], uint32(key.length), key, packet[pos:pos + n]);
            pos += n;
        }
        if (pos != packet.length) revert BadPacket();
        return reader.values(blockRoot, keys, proofs);
    }
}
