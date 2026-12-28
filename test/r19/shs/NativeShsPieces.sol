// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// The native trial commits a list of detached signatures to the block.
/// The proposer signs separately. RANDAO is index zero, followed by the
/// distinct participating vote duties in native order. The caller derives
/// the context, count and index and verifies every required signature.
/// A path alone proves membership, never participation or validity.
library NativeShsPieces {
    error WrongContext();
    error WrongCount();
    error WrongPiece();
    error WrongCommitment();

    uint256 internal constant SIZE = 2264;
    uint256 private constant HEADER = 5;
    uint256 private constant LIMIT = 8193;
    bytes32 private constant NODE = keccak256("6529.MerkleNode.v1");

    function _check(bytes32 context, uint32 count) private pure {
        if (context == 0) revert WrongContext();
        if (count == 0 || count > LIMIT) revert WrongCount();
    }

    function _leaf(uint256 index, bytes32 digest) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.NativeShsSignature.v1"), index, digest));
    }

    function _wrap(bytes32 context, uint32 count, bytes32 top) private pure returns (bytes32) {
        bytes32 root = keccak256(abi.encode(keccak256("6529.NativeShsSignatures.v1"), count, top));
        return
            keccak256(abi.encode(keccak256("6529.NativeShsSidecar.v1"), uint8(1), context, count, count * SIZE, root));
    }

    /// Rebuild the complete ordered commitment once when all bytes are present.
    function commitment(bytes32 context, uint32 count, bytes[] memory signatures) internal pure returns (bytes32) {
        _check(context, count);
        if (signatures.length != count) revert WrongCount();
        bytes32[] memory nodes = new bytes32[](count);
        for (uint256 i; i < count; ++i) {
            if (signatures[i].length != SIZE) revert WrongPiece();
            nodes[i] = _leaf(i, keccak256(signatures[i]));
        }
        uint256 n = count;
        while (n > 1) {
            for (uint256 i; i < n; i += 2) {
                nodes[i / 2] = i + 1 == n ? nodes[i] : keccak256(abi.encode(NODE, nodes[i], nodes[i + 1]));
            }
            n = (n + 1) / 2;
        }
        return _wrap(context, count, nodes[0]);
    }

    /// Open an indexed signature under the descriptor in the authenticated body.
    /// The odd unpaired node is promoted unchanged, consuming no sibling.
    function open(bytes32 context, uint32 count, bytes32 expected, uint32 index, bytes calldata piece)
        internal
        pure
        returns (bytes calldata signature)
    {
        _check(context, count);
        uint256 pos = HEADER + SIZE;
        if (
            piece.length < pos || piece.length > pos + 14 * 32 || piece[0] != 0x01 || uint32(bytes4(piece[1:])) != index
                || index >= count
        ) revert WrongPiece();
        signature = piece[HEADER:pos];
        bytes32 top = _leaf(index, keccak256(signature));
        uint32 last = count - 1;
        while (last != 0) {
            if (index & 1 != 0 || index < last) {
                if (pos + 32 > piece.length) revert WrongPiece();
                bytes32 sibling = bytes32(piece[pos:]);
                top = index & 1 != 0
                    ? keccak256(abi.encode(NODE, sibling, top))
                    : keccak256(abi.encode(NODE, top, sibling));
                pos += 32;
            }
            index >>= 1;
            last >>= 1;
        }
        if (pos != piece.length) revert WrongPiece();
        if (expected == 0 || _wrap(context, count, top) != expected) revert WrongCommitment();
    }
}
