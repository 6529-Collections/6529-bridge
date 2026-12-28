// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

/// @notice Opens a validator StateProof v1 at a block root supplied by the caller.
/// @dev The caller must authenticate the block, choose the exact key, and decode
/// the returned record under the applicable rule version. No finality assertion.
library StateProof {
    error InvalidProof();
    error WrongBlock();
    error WrongKey();

    bytes32 private constant STATE = keccak256("6529.State.v2");
    bytes32 private constant BLOCK = keccak256("6529.BlockRoot.v1");
    bytes32 private constant APP = keccak256("6529.AppStateRoot.v1");
    bytes32 private constant REGISTRATION = keccak256("6529.RegistrationRoot.v1");
    bytes32 private constant PATH = keccak256("6529.StatePath.v1");
    bytes32 private constant LEAF = keccak256("6529.StateLeaf.v1");
    bytes32 private constant NODE = keccak256("6529.StateNode.v1");

    /// @return value The encoded record. Only an authenticated absence returns empty bytes.
    function verify(bytes32 blockRoot, bytes memory expectedKey, bytes calldata proof)
        internal
        pure
        returns (bytes calldata value)
    {
        // 38 bytes of schema, header version and header fields hash, then 420 bytes of StateFields.
        if (proof.length < 458 || bytes6(proof[:6]) != 0x411400010001) revert InvalidProof();
        bytes calldata fields = proof[38:458];
        if (keccak256(abi.encode(BLOCK, uint16(1), _stateHash(fields), bytes32(proof[6:38]))) != blockRoot) {
            revert WrongBlock();
        }

        bytes calldata tree = proof[458:];
        if (tree.length < 45 || expectedKey.length < 2 || expectedKey.length > 128) revert InvalidProof();
        bool registration = expectedKey[0] == 0x0c;
        if (uint8(tree[0]) != (registration ? 2 : 1)) revert InvalidProof();
        bytes32 top = bytes32(tree[9:41]);
        bytes32 root = keccak256(abi.encode(registration ? REGISTRATION : APP, uint64(bytes8(tree[1:9])), top));
        if (root != (registration ? bytes32(fields[92:124]) : bytes32(fields[60:92]))) revert InvalidProof();

        uint256 end = 45 + expectedKey.length;
        if (tree.length < end + 41) revert InvalidProof();
        if (uint32(bytes4(tree[41:45])) != expectedKey.length || keccak256(tree[45:end]) != keccak256(expectedKey)) {
            revert WrongKey();
        }
        bytes32 path = keccak256(abi.encodePacked(PATH, expectedKey));
        return _open(tree[end:], path, bytes2(expectedKey), top);
    }

    function _stateHash(bytes calldata fields) private pure returns (bytes32) {
        // H("6529.State.v2", ...) hashes 18 full ABI words. Expand the five CE integers.
        return keccak256(
            abi.encodePacked(
                STATE,
                fields[:32],
                uint256(uint32(bytes4(fields[32:36]))),
                uint256(uint64(bytes8(fields[36:44]))),
                uint256(uint64(bytes8(fields[44:52]))),
                uint256(uint64(bytes8(fields[52:60]))),
                fields[60:316],
                uint256(uint64(bytes8(fields[316:324]))),
                fields[324:]
            )
        );
    }

    function _open(bytes calldata rest, bytes32 path, bytes2 family, bytes32 top)
        private
        pure
        returns (bytes calldata value)
    {
        // optional<value>, depth, terminal, optional<other>, bitmap, sibling list.
        value = rest[:0];
        if (rest[0] == 0x01) {
            uint256 size = uint32(bytes4(rest[1:5]));
            if (size < 4 || size > 4096 || rest.length < 45 + size) revert InvalidProof();
            value = rest[5:5 + size];
            if (bytes2(value[:2]) != family) revert InvalidProof();
            rest = rest[5 + size:];
        } else if (rest[0] == 0x00) {
            rest = rest[1:];
        } else {
            revert InvalidProof();
        }

        uint256 depth = uint16(bytes2(rest[:2]));
        uint8 terminal = uint8(rest[2]);
        if (depth > 256 || terminal < 1 || terminal > 3) revert InvalidProof();
        if ((terminal == 1) != (value.length != 0) || uint8(rest[3]) != (terminal == 3 ? 1 : 0)) {
            revert InvalidProof();
        }
        rest = rest[4:];
        bytes32 hash;
        if (terminal == 1) {
            hash = keccak256(abi.encode(LEAF, path, keccak256(value)));
        } else if (terminal == 3) {
            if (rest.length < 100) revert InvalidProof();
            bytes32 other = bytes32(rest[:32]);
            bytes32 digest = bytes32(rest[32:64]);
            if ((other | digest) == 0 || other == path || uint256(other ^ path) >> (256 - depth) != 0) {
                revert InvalidProof();
            }
            hash = keccak256(abi.encode(LEAF, other, digest));
            rest = rest[64:];
        }
        // EMPTY starts from the all-zero hash.
        if (_walk(rest, depth, uint256(path), hash) != top) revert InvalidProof();
    }

    function _walk(bytes calldata rest, uint256 depth, uint256 path, bytes32 hash) private pure returns (bytes32) {
        uint256 bitmap = uint256(bytes32(rest[:32]));
        uint256 count = uint32(bytes4(rest[32:36]));
        if (bitmap << depth != 0 || count > depth || rest.length != 36 + 32 * count) revert InvalidProof();

        // Bits are numbered from the root (MSB). Siblings arrive deepest first.
        uint256 cursor = 36;
        while (depth != 0) {
            uint256 mask = uint256(1) << (256 - depth);
            bytes32 sibling;
            if (bitmap & mask != 0) {
                if (cursor == rest.length) revert InvalidProof();
                sibling = bytes32(rest[cursor:cursor + 32]);
                if (sibling == 0) revert InvalidProof();
                cursor += 32;
            }
            hash = path & mask == 0
                ? keccak256(abi.encode(NODE, hash, sibling))
                : keccak256(abi.encode(NODE, sibling, hash));
            --depth;
        }
        if (cursor != rest.length) revert InvalidProof();
        return hash;
    }
}
