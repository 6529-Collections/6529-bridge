// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointReplay} from "./CheckpointReplay.sol";
import {CheckedScheduleFixture} from "./CheckedScheduleFixture.sol";
import {StateProof} from "../../src/r19/StateProof.sol";

contract CheckedScheduleReplayTest is CheckedScheduleFixture {
    function setUp() public {
        loadCheckedHistory();
    }

    function testCheckedHistory() public {
        checkSignedHistory();
    }

    function testScheduleEntriesMatchCommitment() public view {
        checkScheduleEntries();
    }

    function openFinality(bytes32 root, bytes calldata proof) external view returns (bytes32) {
        replay.checkpoint(root);
        return keccak256(StateProof.verify(root, hex"0c1a", proof));
    }

    // Validator record family 0x0C1A, version 1. The retention window
    // keeps the inclusion interval (2), proposer window (4) and one epoch.
    function finalityRecord(uint64 epoch) private view returns (bytes32) {
        (uint64 p, bytes32 prior) = replay.previous();
        (uint64 c, bytes32 current) = replay.current();
        (uint64 f, bytes32 finalized) = replay.finalized();
        return keccak256(
            abi.encodePacked(
                hex"0c1a0001",
                replay.bits(),
                p,
                prior,
                c,
                current,
                f,
                finalized,
                replay.previousWeight(),
                replay.currentWeight(),
                epoch - 7
            )
        );
    }

    function testProofOpensAfterFinalizationOnly() public {
        replayThroughSlot(456);
        bytes32 root = replay.head();
        bytes32 expected = finalityRecord(228);
        bytes memory proof = cpVm.parseJsonBytes(historyJson, ".blocks[24].proofs.finality");
        replayThroughSlot(463);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        this.openFinality(root, proof);
        replayThroughSlot(464);
        (,, uint64 height, uint64 source, uint64 accepted) = replay.checkpoint(root);
        require(
            height == 32 && source == (replay.START() + 456 * replay.SLOT()) / 1000 && accepted == source + 8 hours + 12
        );
        require(this.openFinality(root, proof) == expected);
        replayThroughSlot(466);
        bytes32 other = replay.latest(replay.NETWORK());
        cpVm.expectRevert(StateProof.WrongBlock.selector);
        this.openFinality(other, proof);
        require(replay.details(root).finalAt == accepted);
    }

    function testTransactionsAndResultsBound() public {
        replayThroughSlot(432);
        CheckpointReplay.Frame memory frame = frameAt(433);
        require(frame.txs.length == 2);
        frame.txs[0].signatures[0] ^= 0x01;
        cpVm.expectRevert(CheckpointReplay.WrongVote.selector);
        replay.relay(frame);
        frame = frameAt(433);
        frame.txs[1].feePaid++;
        cpVm.expectRevert(CheckpointReplay.WrongHeader.selector);
        replay.relay(frame);
        require(replay.height() == 8);
    }

    function testStallPreservesPriorAuthority() public {
        replayThroughSlot(468);
        bytes32 announcement = replay.head();
        replayThroughSlot(479);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.checkpoint(announcement);
        CheckpointReplay.Entry[] memory entries = rosterAt(2);
        require(keccak256(abi.encode(entries)) == keccak256(abi.encode(rosterAt(1))));
        entries[0].weight++;
        cpVm.expectRevert(CheckpointReplay.WrongRoster.selector);
        replay.openRoster(20789, entries);
        replayThroughSlot(480);
        require(replay.details(replay.latest(replay.NETWORK())).height == 48);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.checkpoint(announcement);
    }

    function testAnnouncementCannotOpenBeforeFinalization() public {
        replayThroughSlot(451);
        CheckpointReplay.Entry[] memory successor = rosterAt(1);
        cpVm.expectRevert(CheckpointReplay.WrongRoster.selector);
        replay.openRoster(20788, successor);
        replayThroughSlot(456);
        require(replay.height() == 32);
    }
}
