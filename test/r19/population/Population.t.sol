// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Population as P} from "./Population.sol";

interface PopulationVm {
    function expectRevert(bytes4 selector) external;
    function prank(address sender) external;
}

contract PopulationTest {
    PopulationVm private constant VM = PopulationVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    P private checker;

    function setUp() public {
        checker = new P();
    }

    function _item(uint256 id, uint64 weight, uint8 flags) private pure returns (bytes memory row, bytes32 hash) {
        bytes32 key = bytes32(id);
        // Two keys may name the same account.
        bytes32 account = bytes32(uint256((id + 1) / 2));
        row = abi.encodePacked(key, account, weight, flags);
        hash = keccak256(abi.encode(keccak256("6529.ChainRosterLeaf.v1"), key, account, weight, flags & 1, flags >> 1));
    }

    function _join(bytes32 a, uint64 wa, bytes32 b, uint64 wb) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.MerkleSumNode.v1"), a, wa, b, wb));
    }

    function _pin(P.Header memory h) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"), h.day, h.keys, h.top, h.w, h.x, h.f));
    }

    function _three()
        private
        pure
        returns (P.Header memory h, bytes memory a, bytes memory b, bytes memory c, bytes32 left)
    {
        bytes32 l;
        bytes32 r;
        bytes32 tail;
        (a, l) = _item(1, 11, 1);
        (b, r) = _item(2, 23, 2);
        (c, tail) = _item(3, 47, 0);
        left = _join(l, 11, r, 23);
        h = P.Header(20747, 3, _join(left, 34, tail, 47), 81, 23, 11);
    }

    function testOddEntryCarriesAndSharedAccountIsValid() public view {
        (P.Header memory h, bytes memory a, bytes memory b, bytes memory c, bytes32 left) = _three();
        bytes32 root = _pin(h);
        require(checker.verify(root, h, bytes.concat(a, b, c)) == h.top);
        require(keccak256(checker.preimage(root, h)) == root);
        (P.Entry memory tail, uint64 beforeWeight) = checker.member(root, h, 2, c, abi.encodePacked(left, uint64(34)));
        require(tail.keyId == bytes32(uint256(3)) && tail.account == bytes32(uint256(2)));
        require(tail.weight == 47 && tail.flags == 0 && beforeWeight == 34);
    }

    function testRejectWrongPositionSiblingAndExtraPath() public {
        (P.Header memory h,,, bytes memory c, bytes32 left) = _three();
        bytes32 root = _pin(h);
        bytes memory path = abi.encodePacked(left, uint64(34));
        VM.expectRevert(P.WrongBranch.selector);
        checker.member(root, h, 1, c, path);
        VM.expectRevert(P.WrongRows.selector);
        checker.member(root, h, 3, c, path);
        VM.expectRevert(P.WrongBranch.selector);
        checker.member(root, h, 2, c, abi.encodePacked(left, uint64(35)));
        VM.expectRevert(P.WrongBranch.selector);
        checker.member(root, h, 2, c, bytes.concat(path, hex"00"));
        VM.expectRevert(P.WrongBranch.selector);
        checker.member(root, h, 2, c, "");
    }

    function testRejectBadDayHeaderTotalsRowsFlagsAndWeight() public {
        (P.Header memory h, bytes memory a, bytes memory b, bytes memory c,) = _three();
        bytes32 root = _pin(h);
        bytes memory rows = bytes.concat(a, b, c);
        h.day += 1;
        VM.expectRevert(P.WrongRoot.selector);
        checker.verify(root, h, rows);
        h.day -= 1;
        h.x += 1;
        VM.expectRevert(P.WrongRows.selector);
        checker.verify(_pin(h), h, rows);
        h.x -= 1;
        VM.expectRevert(P.WrongRows.selector);
        checker.verify(root, h, bytes.concat(a, b));
        VM.expectRevert(P.WrongRows.selector);
        checker.verify(root, h, bytes.concat(rows, hex"00"));
        rows[71] ^= 0x01;
        VM.expectRevert(P.WrongRows.selector);
        checker.verify(root, h, rows);
        rows[71] ^= 0x01;
        rows[72] = 0x00;
        VM.expectRevert(P.WrongRows.selector);
        checker.verify(root, h, rows);
        rows[72] = 0x03;
        VM.expectRevert(P.WrongRows.selector);
        checker.verify(root, h, rows);
        rows[72] = 0x80;
        VM.expectRevert(P.WrongRows.selector);
        checker.verify(root, h, rows);
    }

    function testEvenMatchingTopMustUseIncreasingIds() public {
        (bytes memory a, bytes32 ah) = _item(3, 1, 2);
        for (uint256 id = 2; id <= 3; ++id) {
            (bytes memory b, bytes32 bh) = _item(id, 1, 2);
            P.Header memory h = P.Header(20747, 2, _join(ah, 1, bh, 1), 2, 2, 0);
            VM.expectRevert(P.WrongRows.selector);
            checker.verify(_pin(h), h, bytes.concat(a, b));
        }
    }

    function testFuzzOneEntryNeedsNoSiblings(uint64 weight) public view {
        if (weight == 0) weight = 1;
        (bytes memory row, bytes32 hash) = _item(1, weight, 2);
        P.Header memory h = P.Header(20747, 1, hash, weight, weight, 0);
        (, uint64 prior) = checker.member(_pin(h), h, 0, row, "");
        require(prior == 0 && checker.verify(_pin(h), h, row) == hash);
    }

    /// A balanced subtree with unit weights. Assemble by a binary frontier
    /// independently of the verifier's level-by-level reduction.
    function _first() private pure returns (bytes memory rows, bytes32 top) {
        rows = new bytes(1024 * 73);
        bytes32[11] memory frontier;
        for (uint256 i; i < 1024; ++i) {
            (bytes memory row, bytes32 hash) = _item(i + 1, 1, 2);
            assembly ("memory-safe") {
                mcopy(add(add(rows, 32), mul(i, 73)), add(row, 32), 73)
            }
            uint64 w = 1;
            uint256 level;
            while ((i & w) != 0) {
                hash = _join(frontier[level], w, hash, w);
                w *= 2;
                ++level;
            }
            frontier[level] = hash;
        }
        return (rows, frontier[10]);
    }

    function testAlignedChunksRequireAllRowsAndAllowNewSender() public {
        (bytes memory rows, bytes32 top) = _first();
        (bytes memory last, bytes32 leaf) = _item(1025, 3, 1);
        P.Header memory h = P.Header(20747, 1025, _join(top, 1024, leaf, 3), 1027, 1024, 3);
        bytes32 root = _pin(h);
        bytes memory tail = abi.encodePacked(leaf, uint64(3));
        bytes memory left = abi.encodePacked(top, uint64(1024));
        VM.expectRevert(P.WrongOffset.selector);
        checker.append(root, h, 1024, last, left);
        VM.expectRevert(P.WrongBranch.selector);
        checker.append(root, h, 0, rows, left);
        VM.prank(address(0x1001));
        require(!checker.append(root, h, 0, rows, tail));
        (, uint32 next,,,, bool complete) = checker.progress(root);
        require(!complete && next == 1024);
        VM.expectRevert(P.WrongOffset.selector);
        checker.append(root, h, 0, rows, tail);
        VM.expectRevert(P.WrongRows.selector);
        checker.append(root, h, 1024, "", left);
        VM.expectRevert(P.WrongBranch.selector);
        checker.append(root, h, 1024, last, tail);
        VM.prank(address(0x1002));
        require(checker.append(root, h, 1024, last, left));
        (, next,,,, complete) = checker.progress(root);
        require(complete && next == 1025);
        VM.expectRevert(P.WrongOffset.selector);
        checker.append(root, h, 1024, last, left);
    }

    function testEnforceOrderAcrossChunksAndCheckFinalTotals() public {
        (bytes memory rows, bytes32 top) = _first();
        for (uint256 id = 1024; id <= 1025; ++id) {
            (bytes memory last, bytes32 leaf) = _item(id, 3, 1);
            P.Header memory h = P.Header(20747, 1025, _join(top, 1024, leaf, 3), 1027, 1024, id == 1024 ? 3 : 2);
            bytes32 root = _pin(h);
            require(!checker.append(root, h, 0, rows, abi.encodePacked(leaf, uint64(3))));
            VM.expectRevert(P.WrongRows.selector);
            checker.append(root, h, 1024, last, abi.encodePacked(top, uint64(1024)));
            (, uint32 next,,,, bool complete) = checker.progress(root);
            require(next == 1024 && !complete);
        }
    }
}
