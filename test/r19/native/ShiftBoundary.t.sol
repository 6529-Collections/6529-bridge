// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeRelay} from "./NativeRelay.sol";
import {NativeEvidence} from "./NativeEvidence.sol";
import {NativeRoster} from "./NativeRoster.sol";
import {NativeFfg as Ffg} from "./NativeFfg.sol";
import {CheckpointBls} from "../CheckpointBls.sol";

interface ShiftVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }

    function readFileBinary(string calldata path) external view returns (bytes memory);
    function getCode(string calldata artifact) external view returns (bytes memory);
    function expectRevert(bytes4 reason) external;
    function prank(address sender) external;
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
}

/// Test-only, conditional execution of the full native verifier. The fixed
/// snapshot after slot 832 supplies all earlier history the next batches read.
/// It assumes the old electorate and does not establish compact finality.
contract ShiftSnapshot is NativeRelay {
    struct Prior {
        bytes32 head;
        bytes32 mix;
        bytes32 roster;
        bytes32[6] ids;
        uint8[8] participation;
        bytes32[2] seeds;
        Ffg.State finality;
    }

    constructor(Start memory start, Prior memory p)
        NativeRelay(0xe84c9c0c736c12120486e3f3c2ad3a150d0c8d2604d0c18dfe605420d794d8fc, start)
    {
        require(keccak256(abi.encode(p)) == 0x19878f40991909709962f00e958639d40ad6daa48b76869bb148caf017c0dcb8);
        slot = 832;
        height = 820;
        skipped = 12;
        head = p.head;
        mix = p.mix;
        state = p.finality;
        announced[20748] = p.roster;
        authorized[20748] = p.roster;
        // No successor has been announced yet. Slot 833 writes target 104.
        targets[102] = Target(p.finality.finalized.root, 816, 804, 0);
        targets[103] = Target(p.finality.current.root, 824, 812, 0);
        mixes[102] = p.seeds[0];
        mixes[103] = p.seeds[1];
        for (uint64 e = 97; e <= 104; ++e) {
            for (uint256 i; i < p.ids.length; ++i) {
                if (p.participation[e - 97] & (1 << i) != 0) seen[e][p.ids[i]] = true;
            }
        }
    }
}

contract ShiftBoundaryTest {
    ShiftVm private constant VM = ShiftVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant E106 = 0x600b0f5ea373f74f1690fe394503c61c120d57e090eebe32f5a2d85f924c7612;
    bytes32 private constant E107 = 0xb06cc15f98caeff43e9ffff097da593a3a8372b96e0c35a689065f7a3ef09823;
    bytes32 private constant OLD = 0x55a2b5d3e90b7e0aa467435684399a1a50c2e3e5eb6a8b69523a9bc5cc750bd2;
    bytes32 private constant NEXT = 0xc246903b7ec8f4dcb4a426655d83910b86e16d0e580a7b0387e22c5251e8be45;
    bytes32 private constant VOTER = 0x3cf596c4cc0577b36e362a3fbe055079aa9eb128b5eb90748ef5fdf650709de1;
    address private constant FIRST = address(0xa01);
    address private constant OTHER = address(0xb02);
    NativeRelay private source;

    struct Batch {
        NativeEvidence.Frame[] frames;
        bytes32 dataHash;
        bytes32 head;
        bytes32 mix;
        Ffg.State finality;
    }

    function load() private returns (NativeRoster.Entry[] memory incoming, Batch[] memory batches) {
        bytes memory data = VM.readFileBinary("fixtures/r19/native/shift/boundary.abi");
        require(sha256(data) == 0x7eb6aa037f7d980f70ca0a462145b10126fd41e46fa14dd8ba504608ca46cde0);
        NativeRelay.Start memory start;
        ShiftSnapshot.Prior memory prior;
        NativeRoster.Entry[] memory old;
        (start, prior, old, incoming, batches) = abi.decode(
            data, (NativeRelay.Start, ShiftSnapshot.Prior, NativeRoster.Entry[], NativeRoster.Entry[], Batch[])
        );
        bytes memory init = bytes.concat(VM.getCode("ShiftBoundary.t.sol:ShiftSnapshot"), abi.encode(start, prior));
        address a;
        assembly ("memory-safe") { a := create(0, add(init, 32), mload(init)) }
        source = NativeRelay(a);
        require(source.slot() == 832 && source.height() == 820 && source.authorized(20748) == OLD);
        require(source.announced(20749) == 0 && source.authorized(20749) == 0 && batches.length == 6);
        require(old[1].keyId == VOTER && old[1].weight == 17339 && old[1].active);
        require(incoming[1].keyId == VOTER && incoming[1].weight == 16561);
        source.openRoster(20748, old);
    }

    function relay(Batch memory b, address sender) private {
        require(keccak256(abi.encodeCall(NativeRelay.relay, (b.frames))) == b.dataHash);
        VM.prank(sender);
        source.relay(b.frames);
        require(source.head() == b.head && source.mix() == b.mix && source.skipped() == 12);
        require(keccak256(abi.encode(source.finality())) == keccak256(abi.encode(b.finality)));
    }

    function beforeBoundary() private view {
        require(source.slot() == 863 && source.height() == 851 && source.announced(20749) == NEXT);
        require(source.authorized(20749) == 0 && !source.seen(107, VOTER));
        Ffg.State memory prior = source.finality();
        require(prior.finalized.epoch == 104 && prior.current.epoch == 106 && prior.current.root == E106);
        require(prior.previousWeight == 101931 && prior.currentWeight == 84592);
        (bytes32 root, uint64 epoch, uint64 atSlot, uint64 atHeight, uint32 rule,) = source.latest();
        require(root == prior.finalized.root && epoch == 104 && atSlot == 832 && atHeight == 820 && rule == 3);
    }

    function prepare() private returns (NativeRoster.Entry[] memory incoming, Batch[] memory batches) {
        (incoming, batches) = load();
        relay(batches[0], FIRST);
        require(source.slot() == 840 && source.announced(20749) == NEXT && source.authorized(20749) == 0);
        for (uint256 i = 1; i < 4; ++i) {
            relay(batches[i], FIRST);
        }
        beforeBoundary();
    }

    function expectedAfterOldVote() private view returns (Ffg.State memory expected) {
        (bytes32 root,, uint64 w, uint64 x, uint64 f) = source.roster(20748);
        require(root == OLD && w == 118013 && x == w && f == 0);
        Ffg.Weights memory outgoing = Ffg.Weights(w, x, f, true);
        (bytes32 prev,,, bytes32 next) = source.targets(106);
        (bytes32 curr,,,) = source.targets(107);
        require(prev == E106 && curr == E107 && next == NEXT);
        // Advance before admitting the vote for slot 863. Both electorates
        // in this step are the old day, even though slot 864 starts Rule 4.
        expected = Ffg.step(source.finality(), 107, prev, curr, outgoing, outgoing);
        Ffg.retain(expected, Ffg.retentionFloor(108, 2, 4));
        require(expected.finalized.epoch == 106 && expected.finalized.root == E106);
        require(expected.previousWeight == 84592 && expected.currentWeight == 0);
        require(Ffg.count(expected, 108, 107, Ffg.Point(106, E106), 17339));
        require(expected.previousWeight == 101931 && expected.currentWeight == 0);
    }

    function transition(address sender) private {
        (NativeRoster.Entry[] memory incoming, Batch[] memory batches) = prepare();
        source.openRoster(20749, incoming);
        require(source.authorized(20749) == 0);
        Ffg.State memory expected = expectedAfterOldVote();
        Batch memory b = batches[4];
        require(b.frames.length == 1 && b.frames[0].state.ruleVersion == 4 && b.frames[0].state.rosterRoot == NEXT);
        require(b.dataHash == 0x91d940372e00bb5ceedc8fb8757642adc8bbbf750bdbd0294c8a112c4d5f3d6b);
        VM.recordLogs();
        relay(b, sender);
        ShiftVm.Log[] memory logs = VM.getRecordedLogs();
        require(logs.length == 3);
        for (uint256 i; i < 3; ++i) {
            require(logs[i].emitter == address(source));
        }
        require(
            logs[0].topics[0] == NativeRelay.Finalized.selector && logs[0].topics[1] == bytes32(uint256(106))
                && logs[0].topics[2] == E106 && abi.decode(logs[0].data, (uint64)) == 836
        );
        require(
            logs[1].topics[0] == NativeRelay.RosterAuthorized.selector && logs[1].topics[1] == bytes32(uint256(20749))
                && logs[1].topics[2] == NEXT && abi.decode(logs[1].data, (bytes32)) == E106
        );
        require(
            logs[2].topics[0] == NativeRelay.Relayed.selector && logs[2].topics[1] == bytes32(uint256(852))
                && logs[2].topics[2] == bytes32(uint256(864)) && logs[2].topics[3] == b.head
        );
        require(source.authorized(20749) == NEXT && source.seen(107, VOTER));
        require(source.slot() == 864 && source.height() == 852);
        require(keccak256(abi.encode(source.finality())) == keccak256(abi.encode(expected)));
        (bytes32 root, uint64 epoch, uint64 atSlot, uint64 atHeight, uint32 rule,) = source.latest();
        require(root == E106 && epoch == 106 && atSlot == 848 && atHeight == 836 && rule == 3);
        relay(batches[5], sender);
        require(source.slot() == 872 && source.finality().finalized.root == E107);
    }

    function testSameSender() public {
        transition(FIRST);
    }

    // Local comparison using the same verified payload. The original
    // delivery report switches senders later in the run.
    function testSenderChangeAtSlot864() public {
        transition(OTHER);
    }

    function testMissingListAndBadOldVoteRollBackAuthorization() public {
        (NativeRoster.Entry[] memory incoming, Batch[] memory batches) = prepare();
        Batch memory b = batches[4];
        VM.expectRevert(NativeRelay.UnknownRoster.selector);
        source.relay(b.frames);
        beforeBoundary();
        source.openRoster(20749, incoming);
        bytes memory point = b.frames[0].votePoints[0];
        b.frames[0].votePoints[0] = new bytes(0);
        VM.expectRevert(CheckpointBls.InvalidPoint.selector);
        source.relay(b.frames);
        beforeBoundary();
        b.frames[0].votePoints[0] = point;
        relay(b, OTHER);
        require(source.authorized(20749) == NEXT && source.seen(107, VOTER));
    }
}
