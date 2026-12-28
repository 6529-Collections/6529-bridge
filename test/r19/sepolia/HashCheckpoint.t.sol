// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {HashCheckpoint} from "./HashCheckpoint.sol";

interface HashVm {
    function readFileBinary(string calldata) external view returns (bytes memory);
    function expectRevert(bytes4 reason) external;
}

/// The digest is independently reproduced from the checked schedule at
/// height 12 in hash_checkpoint_test.py. These tests cover the certificate
/// alone. The separate historical call also checks the application and feed.
contract HashCheckpointTest {
    HashVm constant vm = HashVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 constant DIGEST = 0x89c7d1c64ce0301a230616f60c150b47d18a89f12d085c95acf253332250f9a6;
    HashCheckpoint verifier = new HashCheckpoint();

    function inputs() private view returns (bytes32[6] memory, bytes32[6] memory, uint8, bytes memory) {
        return abi.decode(vm.readFileBinary("fixtures/r19/hash-checkpoint.abi"), (bytes32[6], bytes32[6], uint8, bytes));
    }

    function testFiveOfSix() public view {
        (bytes32[6] memory ids, bytes32[6] memory keys, uint8 mask, bytes memory sigs) = inputs();
        require(mask == 31 && sigs.length == 39280);
        verifier.quorum(DIGEST, ids, keys, mask, sigs);
    }

    function testNoMissingOrAdditionalSeat() public {
        (bytes32[6] memory ids, bytes32[6] memory keys,, bytes memory sigs) = inputs();
        vm.expectRevert(HashCheckpoint.NoQuorum.selector);
        verifier.quorum(DIGEST, ids, keys, 15, sigs);
        vm.expectRevert(HashCheckpoint.NoQuorum.selector);
        verifier.quorum(DIGEST, ids, keys, 95, sigs);
        vm.expectRevert(HashCheckpoint.NoQuorum.selector);
        verifier.quorum(DIGEST, ids, keys, 31, bytes.concat(sigs, hex"00"));
    }

    function testRejectUnregisteredAndRepeatedKeys() public {
        (bytes32[6] memory ids, bytes32[6] memory keys, uint8 mask, bytes memory sigs) = inputs();
        keys[5] = keys[0];
        vm.expectRevert(HashCheckpoint.WrongProfile.selector);
        verifier.quorum(DIGEST, ids, keys, mask, sigs);
    }

    function testEverySignatureBindsTheCheckpoint() public {
        (bytes32[6] memory ids, bytes32[6] memory keys, uint8 mask, bytes memory sigs) = inputs();
        vm.expectRevert(HashCheckpoint.InvalidSignature.selector);
        verifier.quorum(bytes32(0), ids, keys, mask, sigs);
        sigs[sigs.length - 1] ^= 0x01;
        vm.expectRevert(HashCheckpoint.InvalidSignature.selector);
        verifier.quorum(DIGEST, ids, keys, mask, sigs);
    }
}
