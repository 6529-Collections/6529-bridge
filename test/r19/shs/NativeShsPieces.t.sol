// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeShsPieces as P} from "./NativeShsPieces.sol";
import {ShsVm} from "./NativeShs.t.sol";

/// Native transport markers. The signatures in these codec tests are
/// arbitrary fixed-size bytes and carry no authority.
contract NativeShsPiecesTest {
    ShsVm private constant VM = ShsVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant CONTEXT = 0x0707070707070707070707070707070707070707070707070707070707070707;
    bytes32 private constant ONE = 0x7121dcb7fcf624a0781a6af5ba25bda57c8ff73dafa50d40a7136fc387e9405a;
    bytes32 private constant FIVE = 0x57e52bde81a88bac4354204c3e5046ccfef8284a812a79d74adecd6095e75601;
    bytes32 private constant MAXIMUM = 0xe608d39ef7450f95af893e823eb9edb5e38f1e36465b4e55b7372cb47265f714;
    bytes32 private constant LEFT = 0x0380ea5ec96a6e8a8984256fb32c27a5f4acf1fb04e0c8dc0e1c700d0a257f4b;

    function marker(uint32 index) private pure returns (bytes memory) {
        bytes memory tail = new bytes(P.SIZE - 4);
        for (uint256 i; i < tail.length; ++i) {
            tail[i] = 0x2a;
        }
        return bytes.concat(bytes4(index), tail);
    }

    function open(bytes32 context, uint32 count, bytes32 expected, uint32 index, bytes calldata piece)
        external
        pure
        returns (bytes32)
    {
        return keccak256(P.open(context, count, expected, index, piece));
    }

    function root(bytes32 context, uint32 count, bytes[] memory signatures) external pure returns (bytes32) {
        return P.commitment(context, count, signatures);
    }

    function testNativeOneAndFiveCommitments() public view {
        bytes[] memory all = new bytes[](1);
        all[0] = marker(0);
        require(P.commitment(CONTEXT, 1, all) == ONE);
        bytes memory piece = bytes.concat(hex"0100000000", all[0]);
        require(this.open(CONTEXT, 1, ONE, 0, piece) == keccak256(all[0]));
        all = new bytes[](5);
        for (uint32 i; i < 5; ++i) {
            all[i] = marker(i);
        }
        require(P.commitment(CONTEXT, 5, all) == FIVE);
        (all[1], all[2]) = (all[2], all[1]);
        require(P.commitment(CONTEXT, 5, all) != FIVE);
    }

    function testNativeLeftAndPromotedRight() public view {
        bytes memory first = marker(0);
        bytes memory piece = bytes.concat(
            hex"0100000000",
            first,
            hex"0098f47337842017299e572207277b831c68f36e7aad5cb9cfcf17d969bce358",
            hex"50ee26322d5ff699aafe289d0295ad048c7167d6f80af5d1b96639e8650b30fd",
            hex"4ed26a7ba597fe1ae8048b59bf192a940686e3d235f5cb279aa0e353d3e473af"
        );
        require(this.open(CONTEXT, 5, FIVE, 0, piece) == keccak256(first));
        bytes memory last = marker(4);
        piece = bytes.concat(hex"0100000004", last, LEFT);
        require(this.open(CONTEXT, 5, FIVE, 4, piece) == keccak256(last));
        last = marker(8192);
        piece =
            bytes.concat(hex"0100002000", last, hex"2e9ee5dfdc13f91ce03491ccada827fcda66a80b5b8e506edc070b99ed0a3095");
        require(this.open(CONTEXT, 8193, MAXIMUM, 8192, piece) == keccak256(last));
    }

    function testShapeVersionIndexAndCount() public {
        bytes memory last = marker(4);
        bytes memory piece = bytes.concat(hex"0100000004", last, LEFT);
        VM.expectRevert(P.WrongContext.selector);
        this.open(0, 5, FIVE, 4, piece);
        VM.expectRevert(P.WrongCount.selector);
        this.open(CONTEXT, 8194, FIVE, 4, piece);
        VM.expectRevert(P.WrongPiece.selector);
        this.open(CONTEXT, 4, FIVE, 4, piece);
        VM.expectRevert(P.WrongPiece.selector);
        this.open(CONTEXT, 5, FIVE, 1, piece);
        VM.expectRevert(P.WrongPiece.selector);
        this.open(CONTEXT, 5, FIVE, 4, bytes.concat(piece, LEFT));
        VM.expectRevert(P.WrongPiece.selector);
        this.open(CONTEXT, 5, FIVE, 4, bytes.concat(hex"0100000004", last));
        piece[0] = 0x02;
        VM.expectRevert(P.WrongPiece.selector);
        this.open(CONTEXT, 5, FIVE, 4, piece);
    }

    function testContextSignatureAndSiblingBind() public {
        bytes memory piece = bytes.concat(hex"0100000004", marker(4), LEFT);
        VM.expectRevert(P.WrongCommitment.selector);
        this.open(ONE, 5, FIVE, 4, piece);
        VM.expectRevert(P.WrongCommitment.selector);
        this.open(CONTEXT, 5, ONE, 4, piece);
        piece[5] ^= 0x01;
        VM.expectRevert(P.WrongCommitment.selector);
        this.open(CONTEXT, 5, FIVE, 4, piece);
        piece[5] ^= 0x01;
        piece[piece.length - 1] ^= 0x01;
        VM.expectRevert(P.WrongCommitment.selector);
        this.open(CONTEXT, 5, FIVE, 4, piece);
    }

    function testMissingOrWrongSizeList() public {
        bytes[] memory all = new bytes[](1);
        VM.expectRevert(P.WrongCount.selector);
        this.root(CONTEXT, 0, all);
        VM.expectRevert(P.WrongCount.selector);
        this.root(CONTEXT, 2, all);
        all[0] = new bytes(P.SIZE - 1);
        VM.expectRevert(P.WrongPiece.selector);
        this.root(CONTEXT, 1, all);
    }
}
