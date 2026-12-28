// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "./CompactLink.sol";
import {RecoveryLink, RecoveryClock} from "./RecoveryLink.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {FinalizedState} from "../state/IStateBridge.sol";
import {StateFacts} from "../state/StateFacts.sol";

interface RecoveryVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }

    function readFileBinary(string calldata path) external view returns (bytes memory);
    function getCode(string calldata artifact) external view returns (bytes memory);
    function expectRevert(bytes4 reason) external;
    function expectRevert() external;
    function prank(address sender) external;
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
}

contract RecoveryLinkTest {
    RecoveryVm private constant VM = RecoveryVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant PIN = 0x7775db279f0758843f43b8f50d30ee644b554b77f40cd765ff8fbb94c249a4b9;
    bytes32 private constant A = 0xdce50b06ae99b446189dca6c7391a83afd929d18e1584efb97e913e230e8bf2b;
    bytes32 private constant FIRST = 0x78726ee39efd35e98a51eddcd24da70c3a88039479166e7b635c62826b7bd906;
    bytes32 private constant SECOND = 0xebb7098918d302240427c1dee90032a2939795a3f8f9745aa4d6c29c8257f28d;
    bytes32 private constant E = 0xf86c248648b7af201199f6069ad1474d9e4e94383f44676ae6ece94252af9fab;
    bytes32 private constant ADVANCED = keccak256("Advanced(bytes32,uint64,bytes32,uint64)");
    bytes32 private constant PREPARED = keccak256("Prepared(bytes32,uint32,bytes32,bytes32)");

    // Keep all verifier creation code out of this test's runtime.
    function _deploy(string memory artifact, bytes memory args) private returns (address instance) {
        bytes memory init = bytes.concat(VM.getCode(artifact), args);
        require(init.length <= 49152, "init code exceeds limit");
        assembly ("memory-safe") {
            instance := create(0, add(init, 32), mload(init))
        }
        require(instance.code.length > 0 && instance.code.length <= 24576, "deployment or runtime size");
    }

    // Public closed prooflive export, 300-second calendar. Reproduce using
    // tools.r19.compact.Builder(export, openings).package(0, [33, 69, 72]).
    function _fixture() private returns (RecoveryLink bridge, CompactLink.Link[] memory links) {
        bytes memory data = VM.readFileBinary("fixtures/r19/compact/recovery/prooflive.abi");
        require(sha256(data) == 0x767b87e65af02f3a38a99a6810b4180874413efebd90862cdadf4875dddf8723);
        (CompactLink.Start memory start, CompactLink.Point memory initial, bytes memory payload) =
            abi.decode(data, (CompactLink.Start, CompactLink.Point, bytes));
        address helper = _deploy("LinkProofs.sol:LinkProofs", "");
        bridge = RecoveryLink(_deploy("RecoveryLink.sol:RecoveryLink", abi.encode(PIN, start, initial, helper)));
        links = abi.decode(payload, (CompactLink.Link[]));
        require(bridge.bootstrap() == PIN && bridge.latest().blockRoot == A && links.length == 3);
        require(bridge.authorized(20746) == start.state.rosterRoot && bridge.installed(20746) == 0);
    }

    function _one(CompactLink.Link memory link) private pure returns (CompactLink.Link[] memory result) {
        result = new CompactLink.Link[](1);
        result[0] = link;
    }

    function _evidence(bytes32 tag, CompactLink.Link memory link) private pure returns (bytes memory) {
        return bytes.concat(tag, abi.encode(_one(link)));
    }

    function _progress(RecoveryLink bridge, uint32 day, uint64 height, bytes32 root, bytes32 roster) private view {
        (uint64 actualHeight, bytes32 actualRoot, bytes32 actualRoster) = bridge.progress(day);
        require(actualHeight == height && actualRoot == root && actualRoster == roster);
    }

    function _unpublished(RecoveryLink bridge, bytes32 tag) private view {
        require(bridge.latest().blockRoot == A && bridge.latest().height == 0 && bridge.scope() == tag);
        require(bridge.publishedThrough() == 20746 && bridge.authorized(20747) == 0 && bridge.authorized(20748) == 0);
    }

    function testTwoHandoverRescueOnePublication() external {
        (RecoveryLink bridge, CompactLink.Link[] memory links) = _fixture();
        StateFacts facts = StateFacts(_deploy("StateFacts.sol:StateFacts", abi.encode(bridge, PIN)));
        bytes32 tag = bridge.scope();
        bytes32 roster1 = links[0].selected.state.nextRosterRoot;
        bytes32 roster2 = links[1].selected.state.nextRosterRoot;
        VM.recordLogs();
        VM.prank(address(1001));
        bridge.prepare(tag, _one(links[0]));
        _unpublished(bridge, tag);
        _progress(bridge, 20747, 264, FIRST, roster1);
        require(bridge.installed(20747) == roster1 && bridge.installed(20748) == 0);

        VM.prank(address(1002));
        bridge.prepare(tag, _one(links[1]));
        _unpublished(bridge, tag);
        _progress(bridge, 20747, 264, FIRST, roster1);
        _progress(bridge, 20748, 552, SECOND, roster2);
        require(bridge.installed(20748) == roster2);
        // The terminal block of the second handover is also the endpoint
        // selected by the third link. A valid opening alone cannot publish it.
        bytes memory opening = links[1].proofs[8];
        VM.expectRevert(StateFacts.WrongSnapshot.selector);
        facts.value(E, hex"0c1a", opening);

        VM.prank(address(1003));
        FinalizedState memory end = bridge.advance(_evidence(tag, links[2]));
        require(end.blockRoot == E && end.epoch == 72 && end.height == 576 && end.slot == 576);
        require(keccak256(abi.encode(bridge.latest())) == keccak256(abi.encode(end)));
        require(bridge.scope() != tag && bridge.publishedThrough() == 20748);
        require(bridge.authorized(20747) == roster1 && bridge.authorized(20748) == roster2);
        _progress(bridge, 20747, 0, 0, 0);
        _progress(bridge, 20748, 0, 0, 0);
        (bool present, bytes memory value) = facts.value(E, hex"0c1a", opening);
        require(present && value.length == 149 && bytes4(value) == 0x0c1a0001);

        RecoveryVm.Log[] memory logs = VM.getRecordedLogs();
        uint256 updates;
        uint256 prepared;
        for (uint256 i; i < logs.length; ++i) {
            if (logs[i].emitter != address(bridge)) continue;
            if (logs[i].topics[0] == PREPARED) {
                require(logs[i].topics[1] == tag && updates == 0);
                ++prepared;
            }
            if (logs[i].topics[0] == ADVANCED) {
                require(logs[i].topics[1] == E && uint256(logs[i].topics[2]) == 576);
                ++updates;
            }
        }
        require(updates == 1 && prepared == 2);
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.advance(_evidence(tag, links[2]));
    }

    function testTerminalOpeningRollbackAndAnotherSenderRetries() external {
        (RecoveryLink bridge, CompactLink.Link[] memory links) = _fixture();
        bytes32 tag = bridge.scope();
        bridge.prepare(tag, _one(links[0]));
        bridge.prepare(tag, _one(links[1]));
        bytes memory valid = _evidence(tag, links[2]);
        links[2].proofs[8] = links[1].proofs[8];
        VM.expectRevert();
        bridge.advance(_evidence(tag, links[2]));
        _unpublished(bridge, tag);
        _progress(bridge, 20748, 552, SECOND, links[1].selected.state.nextRosterRoot);
        VM.prank(address(1004));
        require(bridge.advance(valid).blockRoot == E);
    }

    function testAbandonedPathAllowsShorterPublicationAndFreshResume() external {
        (RecoveryLink bridge, CompactLink.Link[] memory links) = _fixture();
        bytes32 oldTag = bridge.scope();
        bridge.prepare(oldTag, _one(links[0]));
        bridge.prepare(oldTag, _one(links[1]));
        // A new operator omits lists already installed by the earlier work.
        links[0].current = new NativeRoster.Entry[](0);
        links[0].successor = new NativeRoster.Entry[](0);
        links[1].successor = new NativeRoster.Entry[](0);
        VM.prank(address(1010));
        require(bridge.advance(_evidence(oldTag, links[0])).blockRoot == FIRST);
        bytes32 fresh = bridge.scope();
        require(fresh != oldTag && bridge.publishedThrough() == 20747);
        require(bridge.authorized(20748) == 0 && bridge.installed(20748) != 0);
        _progress(bridge, 20748, 0, 0, 0);
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.prepare(oldTag, _one(links[1]));
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.advance(_evidence(oldTag, links[2]));
        // Re-tagging alone cannot turn a cached list into active authority.
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.advance(_evidence(fresh, links[2]));
        VM.prank(address(1011));
        bridge.prepare(fresh, _one(links[1]));
        require(bridge.latest().blockRoot == FIRST && bridge.authorized(20748) == 0);
        VM.prank(address(1012));
        require(bridge.advance(_evidence(fresh, links[2])).blockRoot == E);
    }

    function testPreparationIsBoundedAndOrdered() external {
        (RecoveryLink bridge, CompactLink.Link[] memory links) = _fixture();
        bytes32 tag = bridge.scope();
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.prepare(tag, new CompactLink.Link[](0));
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.prepare(tag, links);
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.advance(bytes.concat(tag, abi.encode(links)));
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.prepare(tag, _one(links[1]));
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.prepare(tag, _one(links[2]));
        _progress(bridge, 20747, 0, 0, 0);
        // Day 20763 is the last scheduled day and cannot stage day 20764.
        links[2].selected.state.epoch = 17 * 36 + 33;
        links[2].selected.state.nextRosterRoot = bytes32(uint256(1));
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.prepare(tag, _one(links[2]));
        bridge.prepare(tag, _one(links[0]));
        VM.expectRevert(CompactLink.BadSequence.selector);
        bridge.prepare(tag, _one(links[0]));
        _progress(bridge, 20747, 264, FIRST, links[0].selected.state.nextRosterRoot);
        _unpublished(bridge, tag);
    }

    // The 30-second fixture supplies the public origin only. The signed
    // recovery cases above use the separate 300-second prooflive archive.
    function testRecoveryClockPinnedOrigin() external {
        bytes memory data = VM.readFileBinary("fixtures/r19/native/clock.abi");
        require(sha256(data) == 0x98ed14b03b372d8a3e9e5f01da491873d7b76551f86bee8441a49d435fc5db15);
        CompactLink.Start memory start = abi.decode(data, (CompactLink.Start));
        CompactLink.Point memory initial;
        initial.state = start.state;
        address helper = _deploy("ClockLink.sol:ClockOpenings", "");
        bytes32 pin = 0xd18034e9a174b62fd6a526229c0e95e2a6c238ff93b4107795ecb2cbc3ddada3;
        RecoveryClock bridge =
            RecoveryClock(_deploy("RecoveryLink.sol:RecoveryClock", abi.encode(pin, start, initial, helper)));
        FinalizedState memory a = bridge.latest();
        require(bridge.bootstrap() == pin && a.blockRoot == start.root && a.height == 0 && a.slot == 0);
        require(bridge.scope() == keccak256(abi.encode(block.chainid, address(bridge), pin, a)));
        require(bridge.publishedThrough() == 20746 && bridge.authorized(20746) == start.state.rosterRoot);
        require(bridge.installed(20746) == 0 && bridge.authorized(20747) == 0);
        (uint64 height, bytes32 root, bytes32 roster) = bridge.progress(20747);
        require(height == 0 && root == 0 && roster == 0);
    }
}
