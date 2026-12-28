// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox} from "../src/Outbox.sol";

/// Reproduces the validator branch's outboxEntry test vector at 3cab0c280.
/// The vector IDs are inputs to the list proof. They confer no delivery authority.
contract OutboxTest {
    bytes32 constant A = 0x69475f46bed1fcbd259b42cd9dced67901848395655d2ca57e3f6a513b2dd8c7;
    bytes32 constant B = 0x1595fd4b998938f4c867083ec9cabd72a4f8d69c2c56139adfb1ae0f2eb5e626;
    bytes32 constant C = 0x69bc0c1ad97c122766c7530e85c0fa4a48ce09c128dddb20076eb1c059165d6d;
    bytes32 constant R3 = 0x49c00d148e835d19cd9818441349549e62f3a9ef6f44786e93800d3c0a179345;

    function opened(bytes32 leaf, uint32 i, uint32 n, bytes32[] calldata path) external pure returns (bytes32) {
        return Outbox.open(leaf, i, n, path);
    }

    function testF10ListRootsAndOpenings() public view {
        require(Outbox.fold(new bytes32[](0)) == 0);
        bytes32[] memory list = new bytes32[](1);
        list[0] = A;
        require(Outbox.fold(list) == 0x21fee0804c33abe98899d23f962c0c6473e01935310389325be4adbf8e7ecc25);
        list = new bytes32[](2);
        list[0] = A;
        list[1] = B;
        require(Outbox.fold(list) == 0x10aec17dbff50aa633f81c46a72d33da97e645f9dea3c6f7b9aadaf090eec822);
        list = new bytes32[](3);
        list[0] = A;
        list[1] = B;
        list[2] = C;
        require(Outbox.fold(list) == R3);
        bytes32[] memory middle = new bytes32[](2);
        middle[0] = A;
        middle[1] = C;
        require(this.opened(B, 1, 3, middle) == R3);
        bytes32[] memory last = new bytes32[](1);
        last[0] = Outbox.node(A, B);
        require(this.opened(C, 2, 3, last) == R3);
        (bool ok,) = address(this).staticcall(abi.encodeCall(this.opened, (C, 2, 3, middle)));
        require(!ok);
    }
}
