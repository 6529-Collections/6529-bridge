// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../src/r19/StateProof.sol";

interface StateProofVm {
    function expectRevert(bytes4 selector) external;
}

/// Small synthetic trees exercise the wire format apart from the identity fixtures.
contract StateProofV1Test {
    StateProofVm constant vm = StateProofVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function verify(bytes32 root, bytes calldata key, bytes calldata proof) external pure returns (bytes memory) {
        return StateProof.verify(root, key, proof);
    }

    // Build a registration proof. The test owns both the commitment and the query.
    function _proof(bytes32 top, uint64 n, bytes memory key, bytes memory tail)
        internal
        pure
        returns (bytes32 root, bytes memory proof)
    {
        bytes32[18] memory words;
        words[0] = keccak256("6529.State.v2");
        words[7] = keccak256(abi.encode(keccak256("6529.RegistrationRoot.v1"), n, top));
        root =
            keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), keccak256(abi.encode(words)), bytes32(0)));
        proof = abi.encodePacked(
            hex"411400010001",
            bytes32(0),
            new bytes(92),
            words[7],
            new bytes(296),
            uint8(2),
            n,
            top,
            uint32(key.length),
            key,
            tail
        );
    }

    function testEmptyAndOtherLeaf() external view {
        bytes memory key = hex"0c0101";
        bytes memory empty = abi.encodePacked(hex"0000000200", bytes32(0), uint32(0));
        (bytes32 root, bytes memory proof) = _proof(0, 0, key, empty);
        require(this.verify(root, key, proof).length == 0);

        bytes32 other = keccak256(abi.encodePacked(keccak256("6529.StatePath.v1"), hex"0c0102"));
        bytes32 digest = keccak256(hex"0c010001");
        bytes32 top = keccak256(abi.encode(keccak256("6529.StateLeaf.v1"), other, digest));
        bytes memory leaf = abi.encodePacked(hex"0000000301", other, digest, bytes32(0), uint32(0));
        (root, proof) = _proof(top, 1, key, leaf);
        require(this.verify(root, key, proof).length == 0);
    }

    function testInvalidOtherLeafAndBitmap() external {
        bytes memory key = hex"0c0101";
        bytes32 path = keccak256(abi.encodePacked(keccak256("6529.StatePath.v1"), key));
        bytes32 digest = keccak256(hex"0c010001");
        bytes32 own = keccak256(abi.encode(keccak256("6529.StateLeaf.v1"), path, digest));
        bytes memory leaf = abi.encodePacked(hex"0000000301", path, digest, bytes32(0), uint32(0));
        (bytes32 root, bytes memory proof) = _proof(own, 1, key, leaf);
        vm.expectRevert(StateProof.InvalidProof.selector);
        this.verify(root, key, proof);

        // Even an unused low bit must be clear at depth zero.
        bytes memory tail = abi.encodePacked(hex"0000000200", uint256(1), uint32(0));
        (root, proof) = _proof(0, 0, key, tail);
        vm.expectRevert(StateProof.InvalidProof.selector);
        this.verify(root, key, proof);
    }

    function testFullDepthLeafAndCanonicalEncoding() external {
        bytes memory key = hex"0c0101";
        bytes memory value = hex"0c010001";
        bytes32 path = keccak256(abi.encodePacked(keccak256("6529.StatePath.v1"), key));
        bytes32 hash = keccak256(abi.encode(keccak256("6529.StateLeaf.v1"), path, keccak256(value)));
        bytes32 sibling = keccak256("deepest");
        bytes32 tag = keccak256("6529.StateNode.v1");
        for (uint256 i; i < 256; ++i) {
            bytes32 side = i == 0 ? sibling : bytes32(0);
            hash = uint256(path) >> i & 1 == 0
                ? keccak256(abi.encode(tag, hash, side))
                : keccak256(abi.encode(tag, side, hash));
        }
        bytes memory tail = abi.encodePacked(hex"0100000004", value, hex"01000100", uint256(1), uint32(1), sibling);
        (bytes32 root, bytes memory proof) = _proof(hash, 2, key, tail);
        require(keccak256(this.verify(root, key, proof)) == keccak256(value));
        vm.expectRevert(StateProof.InvalidProof.selector);
        this.verify(root, key, bytes.concat(proof, hex"00"));
        proof[proof.length - 33] = 0;
        vm.expectRevert(StateProof.InvalidProof.selector);
        this.verify(root, key, proof);
    }

    function testFuzzOneByteChangeMustFail(uint16 position, uint8 delta) external view {
        bytes memory key = hex"0c0101";
        bytes memory empty = abi.encodePacked(hex"0000000200", bytes32(0), uint32(0));
        (bytes32 root, bytes memory proof) = _proof(0, 0, key, empty);
        proof[position % proof.length] ^= bytes1(delta == 0 ? 1 : delta);
        try this.verify(root, key, proof) {
            revert("accepted altered proof");
        } catch (bytes memory reason) {
            bytes4 code = bytes4(reason);
            require(
                code == StateProof.WrongBlock.selector || code == StateProof.WrongKey.selector
                    || code == StateProof.InvalidProof.selector
            );
        }
    }
}
