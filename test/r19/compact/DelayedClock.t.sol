// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FinalizedState} from "../state/IStateBridge.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {CompactLink} from "./CompactLink.sol";
import {DelayOpenings} from "./DelayOpenings.sol";
import {DelayedClock} from "./DelayedClock.sol";

interface DelayVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 error) external;
    function prank(address sender) external;
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
}

contract DelayedClockTest {
    DelayVm private constant vm = DelayVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant PIN = 0x7a4b5870fdc0db1ec23b5963a2c555a4a08fc63696ade0499c7493b88a708014;
    bytes32 private constant ROOT86 = 0x64ea170e84b48a243d041b8c5587b810deb188ccd991de7a3c62aad3fd1c3e05;
    bytes32 private constant TARGET89 = 0x12382417edb173afedb32575888917cc1ea90a5ac9463073f291408c5f925f8a;
    bytes32 private constant ROOT87 = 0xf3f4b9749ee31aeb0a272b9a5cfb164a3951a206613f2c07371a1a718fb485c9;
    bytes32 private constant TARGET91 = 0xd79b552c883cfa3526f0826264e14c4cdd298ff4ec1ab45bb2a6d60b908af621;

    function _setup(bool second) private returns (DelayedClock clock, bytes memory body) {
        CompactLink.Start memory start;
        if (second) {
            bytes memory f = vm.readFileBinary("fixtures/r19/compact/delay-pair-87.abi");
            require(sha256(f) == 0x453f47f8d30ee7f1dc18469057607c877f080c48966367c5f1725aaf1aac7fe4);
            (start,, body,,,) = abi.decode(f, (CompactLink.Start, CompactLink.Point, bytes, bytes, bytes, bytes));
        } else {
            bytes memory f = vm.readFileBinary("fixtures/r19/compact/delayed.abi");
            require(sha256(f) == 0x10495bbe9e7427fd55d0cc44cce523aaeeebf1e37087440c99c5c1f032f359e6);
            (start, body) = abi.decode(f, (CompactLink.Start, bytes));
        }
        clock = new DelayedClock(start, new DelayOpenings());
        require(clock.bootstrap() == PIN && clock.latest().height == 0);
    }

    function _event(DelayVm.Log memory item, address sender, string memory sig, bytes32 a, bytes32 b, bytes memory data)
        private
        pure
    {
        require(item.emitter == sender && item.topics.length == 3);
        require(item.topics[0] == keccak256(bytes(sig)) && item.topics[1] == a && item.topics[2] == b);
        require(keccak256(data) == keccak256(item.data));
    }

    function _accept(bool second) private {
        (DelayedClock clock, bytes memory payload) = _setup(second);
        vm.recordLogs();
        vm.prank(address(0xB0B));
        FinalizedState memory state = clock.advance(payload);
        DelayVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 3 && keccak256(abi.encode(state)) == keccak256(abi.encode(clock.latest())));
        bytes32 root = second ? ROOT87 : ROOT86;
        bytes32 target = second ? TARGET91 : TARGET89;
        uint64 t = second ? 91 : 89;
        require(state.epoch == (second ? 87 : 86) && state.blockRoot == root && state.blockRoot != target);
        require(state.height == (second ? 695 : 688) && state.slot == state.epoch * 8);
        require(state.nativeTimeMs == 1792454400000 + state.slot * 30000 && state.rule == 1);
        _event(
            logs[0],
            address(clock),
            "Realized(uint64,bytes32,uint64,bytes32)",
            bytes32(uint256(state.epoch)),
            root,
            abi.encode(t, target)
        );
        _event(
            logs[1],
            address(clock),
            "Endorsed(uint64,bytes32,uint64,uint64,uint32)",
            bytes32(uint256(t)),
            target,
            abi.encode(uint64(5), t + 2, uint32(0x2f))
        );
        _event(
            logs[2],
            address(clock),
            "Advanced(bytes32,uint64,bytes32,uint64)",
            root,
            bytes32(uint256(state.height)),
            abi.encode(state.stateRoot, state.nativeTimeMs)
        );
        vm.expectRevert(DelayedClock.BadLink.selector);
        clock.advance(payload);
        require(clock.latest().blockRoot == root && clock.authorized(20747) == 0);
    }

    function testFifthVoteIsPreviousAndEndorsesOnlyTheRealizedBlock() external {
        _accept(false);
    }

    function testBothEpochsJustifiedAtOneStepWithSkippedInterveningStart() external {
        _accept(true);
    }

    function _refuse(DelayedClock clock, DelayedClock.Link memory link) private {
        (bool ok,) = address(clock).call(abi.encodeCall(DelayedClock.advance, (abi.encode(link))));
        require(!ok && clock.latest().height == 0 && clock.installed(20746) == 0 && clock.authorized(20747) == 0);
    }

    function testFourBeforeTheBoundaryAreInsufficientEvenWhenTheFifthIsInsideIt() external {
        (DelayedClock clock, bytes memory payload) = _setup(false);
        DelayedClock.Link memory link = abi.decode(payload, (DelayedClock.Link));
        require(link.suffix.length == 15 && link.boundaries.length == 3);
        NativeEvidence.Frame[] memory shorter = new NativeEvidence.Frame[](7);
        for (uint256 i; i < 7; ++i) {
            shorter[i] = link.suffix[i];
        }
        require(shorter[6].state.height == 714 && shorter[6].state.epoch == 90 && shorter[6].votePoints.length == 1);
        link.suffix = shorter;
        bytes[] memory boundaries = new bytes[](2);
        boundaries[0] = link.boundaries[0];
        boundaries[1] = link.boundaries[1];
        link.boundaries = boundaries;
        vm.expectRevert(DelayedClock.NoEndorsement.selector);
        clock.advance(abi.encode(link));
        require(clock.installed(20746) == 0);
        vm.prank(address(0xBEeF));
        require(clock.advance(payload).blockRoot == ROOT86);
    }

    function testCheckBothPathsPreviouslyKnownRosterAndNativeParticipation() external {
        (DelayedClock clock, bytes memory payload) = _setup(false);
        DelayedClock.Link memory link = abi.decode(payload, (DelayedClock.Link));
        for (uint256 i; i < 2; ++i) {
            link.ancestry[i][34] ^= bytes1(0x01);
            _refuse(clock, link);
            link.ancestry[i][34] ^= bytes1(0x01);
        }
        link.current[4].weight += 1;
        _refuse(clock, link);
        link.current[4].weight -= 1;
        for (uint256 i; i < 8; ++i) {
            bytes memory v = link.parentProofs[i];
            v[v.length - 1] ^= bytes1(0x01);
            _refuse(clock, link);
            v[v.length - 1] ^= bytes1(0x01);
        }
        require(clock.advance(abi.encode(link)).blockRoot == ROOT86);
    }

    function testAllRealizationOpeningsAndLateSignatureMustMatch() external {
        (DelayedClock clock, bytes memory payload) = _setup(false);
        DelayedClock.Link memory link = abi.decode(payload, (DelayedClock.Link));
        for (uint256 i; i < 3; ++i) {
            bytes memory v = link.boundaries[i];
            v[v.length - 1] ^= bytes1(0x01);
            _refuse(clock, link);
            v[v.length - 1] ^= bytes1(0x01);
        }
        link.suffix[6].votePoints[0][0] ^= bytes1(0x01);
        _refuse(clock, link);
        require(clock.advance(payload).blockRoot == ROOT86);
    }

    function testOnlyPinnedGenesisAndLocalEntryPoint() external {
        (DelayedClock clock, bytes memory payload) = _setup(false);
        DelayedClock.Link memory link = abi.decode(payload, (DelayedClock.Link));
        vm.expectRevert(DelayedClock.BadLink.selector);
        clock.verify(link);
        bytes memory f = vm.readFileBinary("fixtures/r19/compact/delayed.abi");
        (CompactLink.Start memory start,) = abi.decode(f, (CompactLink.Start, bytes));
        DelayOpenings helper = new DelayOpenings();
        start.schedule[17] ^= bytes32(uint256(1));
        vm.expectRevert(DelayedClock.BadBootstrap.selector);
        new DelayedClock(start, helper);
    }
}
