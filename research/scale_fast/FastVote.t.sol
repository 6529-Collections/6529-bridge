// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FastVote} from "./FastVote.sol";
import {UnitRoster} from "../../test/r19/scale/UnitRoster.sol";
import {CheckpointBls} from "../../test/r19/CheckpointBls.sol";
import {NativeRoster} from "../../test/r19/native/NativeRoster.sol";
import {NativeRelay} from "../../test/r19/native/NativeRelay.sol";
import {NativeEvidence} from "../../test/r19/native/NativeEvidence.sol";

interface FastVoteVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 selector) external;
    function prank(address sender) external;
}

/// Expose only the signers buffer for offline differential tests. These vectors
/// can repeat a roster position. They exercise no voting or caching authority.
contract FastVoteProbe is FastVote {
    constructor(address draw) FastVote(draw) {}

    function collect(bytes calldata item, bytes calldata order)
        external
        view
        returns (bytes memory keys, uint64 count, uint256 allocated)
    {
        require(next == size && order.length % 2 == 0 && item.length == 254 + order.length);
        uint256 cursor;
        assembly ("memory-safe") { cursor := mload(0x40) }
        (keys, count) = _collect(item, order, order.length / 2);
        assembly ("memory-safe") { allocated := sub(mload(0x40), cursor) }
    }
}

contract FastVoteTest {
    FastVoteVm private constant vm = FastVoteVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    FastVoteProbe private probe;
    bytes[6] private normalized;
    bytes32 private seed;
    bytes private item;
    bytes private affine;

    function key(bytes calldata compressed, bytes calldata point) external view returns (bytes memory) {
        return CheckpointBls.key(compressed, point);
    }

    function ballot(bytes calldata mixBlock, bytes calldata blockData) external pure returns (bytes32, bytes memory) {
        uint256 start = 422 + 25 * uint256(uint32(bytes4(mixBlock[322:326])));
        return (bytes32(mixBlock[start + 114:]), blockData[blockData.length - 256:]);
    }

    function setUp() public {
        bytes memory data = vm.readFileBinary("fixtures/r19/native-votes.abi");
        require(sha256(data) == 0xb8fbc7a668416ce7a44808b53bbcc96b32b85e11ba142556dc62dabb2e4077e2);
        (NativeRelay.Start memory s, NativeRoster.Entry[] memory old,, NativeEvidence.Frame[] memory frames) =
            abi.decode(data, (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[]));
        require(old.length == 6);
        UnitRoster draw = new UnitRoster(s.state.networkId, s.state.rosterRoot, 6);
        probe = new FastVoteProbe(address(draw));
        bytes memory rows;
        bytes memory keys;
        for (uint256 i; i < old.length; ++i) {
            NativeRoster.Entry memory e = old[i];
            require(e.weight == 1 && e.active && !e.first);
            rows = bytes.concat(rows, abi.encodePacked(e.keyId, e.account, e.weight, bytes1(0x02)));
            keys = bytes.concat(keys, e.pubkey, e.uncompressed);
            normalized[i] = this.key(e.pubkey, e.uncompressed);
        }
        draw.append(0, rows, "");
        (seed, item) = this.ballot(frames[46].signedBlock, frames[62].signedBlock);
        affine = frames[62].votePoints[0];
        draw.prepare(7, seed);
        vm.prank(address(0x1111));
        probe.append(0, keys);
    }

    function testSignedVoteStillChecksSeedOrderAndReplay() public {
        vm.expectRevert(UnitRoster.MissingDuty.selector);
        probe.verify(bytes32(0), item, affine, hex"0005");
        vm.expectRevert(FastVote.BadCommittee.selector);
        probe.verify(seed, item, affine, hex"0004");
        vm.prank(address(0x2222));
        require(probe.verify(seed, item, affine, hex"0005") == 1);
        require(probe.checked(seed, item) == 1);
        vm.expectRevert(FastVote.AlreadyVerified.selector);
        probe.verify(seed, item, affine, hex"0005");
    }

    function testChangedCountRequiresMatchingSignature() public {
        bytes memory changed = item;
        changed[159] = 0;
        vm.expectRevert(FastVote.BadCommittee.selector);
        probe.verify(seed, changed, affine, hex"0005");
        changed[159] = 0x02;
        vm.expectRevert(CheckpointBls.BadSignature.selector);
        probe.verify(seed, changed, affine, hex"0005");
        require(!probe.verified(seed, changed));
        require(probe.verify(seed, item, affine, hex"0005") == 1);
    }

    function _msm(bytes memory input) private view returns (bytes memory result) {
        bool ok;
        (ok, result) = address(0x0c).staticcall(input);
        require(ok && result.length == 128);
    }

    /// The last 96 bytes look deliberately non-unit. They must be outside
    /// the count scan, including when the final word is short.
    function _vector(uint256 n, uint256 position, uint16 scalar) private view {
        bytes memory body = new bytes(254 + 2 * n);
        bytes memory order = new bytes(2 * n);
        bytes memory referenceInput;
        uint64 distinct;
        for (uint256 i; i < n; ++i) {
            uint16 count = i == position ? scalar : i % 5 == 0 && n > 1 ? 0 : 1;
            body[158 + 2 * i] = bytes2(count)[0];
            body[159 + 2 * i] = bytes2(count)[1];
            // The synthetic helper cycles through six checked public points.
            // forge-lint: disable-next-line(unsafe-typecast)
            order[2 * i + 1] = bytes1(uint8(i % 6));
            if (count == 0) continue;
            ++distinct;
            referenceInput = bytes.concat(referenceInput, normalized[i % 6], bytes32(uint256(count)));
        }
        for (uint256 i = 158 + 2 * n; i < body.length; ++i) {
            body[i] = 0xff;
        }
        (bytes memory actual, uint64 participants, uint256 allocated) = probe.collect(body, order);
        require(participants == distinct);
        bytes memory referencePoint = _msm(referenceInput);
        require(keccak256(_msm(actual)) == keccak256(referencePoint));
        if (scalar > 1) {
            require(allocated == 32 + 160 * n && keccak256(actual) == keccak256(referenceInput));
        } else {
            require(allocated == 288 && actual.length == 160);
            require(keccak256(actual) == keccak256(bytes.concat(referencePoint, bytes32(uint256(1)))));
        }
    }

    function testZeroAndOneUseFixedSpaceWithSameResultAsFullMSM() public view {
        uint256[7] memory lengths = [uint256(1), 6, 15, 16, 17, 32, 33];
        for (uint256 i; i < lengths.length; ++i) {
            _vector(lengths[i], lengths[i], 1);
        }
    }

    function testMixedCountsUseFullMSMEvenAcrossWordBoundaries() public view {
        _vector(6, 2, 2);
        _vector(33, 0, 256);
        _vector(33, 15, 65535);
        _vector(33, 16, 257);
        _vector(33, 31, 2);
        _vector(33, 32, 3);
    }

    function testMaximumLocalDutyBufferSize() public view {
        uint256 n = 1725;
        bytes memory body = new bytes(254 + 2 * n);
        bytes memory order = new bytes(2 * n);
        for (uint256 i; i < n; ++i) {
            body[159 + 2 * i] = 0x01;
            // forge-lint: disable-next-line(unsafe-typecast)
            order[2 * i + 1] = bytes1(uint8(i % 6));
        }
        (bytes memory sum, uint64 participants, uint256 allocated) = probe.collect(body, order);
        require(allocated == 288 && sum.length == 160 && participants == n);
        body[159 + 2 * (n - 1)] = 0x02;
        (sum, participants, allocated) = probe.collect(body, order);
        require(allocated == 276032 && sum.length == 276000 && participants == n);
    }
}
