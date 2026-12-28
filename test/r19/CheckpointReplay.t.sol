// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointFixture} from "./CheckpointFixture.sol";
import {CheckpointReplay} from "./CheckpointReplay.sol";
import {CheckpointBls} from "./CheckpointBls.sol";
import {StateFields} from "../../src/StateV2.sol";

contract CheckpointReplayTest is CheckpointFixture {
    bytes32 private network;

    function setUp() public {
        loadHistory();
        network = replay.NETWORK();
    }

    function testScheduleCommitment() public view {
        string memory json = historyJson;
        bytes32[2] memory leaves;
        for (uint256 i; i < 2; ++i) {
            string memory path = string.concat(".rules.schedule[", cpVm.toString(i), "].");
            uint256 version = cpVm.parseJsonUint(json, string.concat(path, "version"));
            bytes memory params = cpVm.parseJsonBytes(json, string.concat(path, "params"));
            bytes32 paramsHash = keccak256(abi.encode(keccak256("6529.RuleParams.v1"), keccak256(params)));
            leaves[i] = keccak256(
                abi.encode(keccak256("6529.RuleSchedule.v2"), version, paramsHash, 0, replay.START(), bytes32(0))
            );
        }
        bytes32 top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), leaves));
        require(keccak256(abi.encode(keccak256("6529.RuleScheduleRoot.v2"), 2, top)) == replay.SCHEDULE());
    }

    function testValidatorHistory() public {
        string memory json = historyJson;
        for (uint64 i = 1; i <= 34; ++i) {
            replayTo(i);
            string memory path = string.concat(".blocks[", cpVm.toString(i - 1), "].");
            require(replay.head() == cpVm.parseJsonBytes32(json, string.concat(path, "root")), "block");
            require(replay.bits() == cpVm.parseJsonUint(json, string.concat(path, "bits")), "bits");
            require(
                replay.previousWeight() == cpVm.parseJsonUint(json, string.concat(path, "prevTargetWeight")), "previous"
            );
            require(
                replay.currentWeight() == cpVm.parseJsonUint(json, string.concat(path, "currTargetWeight")), "current"
            );
            (uint64 epoch, bytes32 root) = replay.current();
            require(epoch == cpVm.parseJsonUint(json, string.concat(path, "justifiedEpoch")), "justified epoch");
            require(root == cpVm.parseJsonBytes32(json, string.concat(path, "justifiedRoot")), "justified");
            (epoch, root) = replay.finalized();
            require(epoch == cpVm.parseJsonUint(json, string.concat(path, "finalizedEpoch")), "finalized epoch");
            require(root == cpVm.parseJsonBytes32(json, string.concat(path, "finalizedRoot")), "finalized");
            if (epoch > 0) {
                require(replay.latest(network) == root);
                checkFields(root, epoch * 2);
            }
        }
    }

    function checkFields(bytes32 root, uint64 slot) private view {
        bytes memory state = frameAt(slot).state;
        (, StateFields memory s) = abi.decode(state, (bytes32, StateFields));
        CheckpointReplay.Observation memory o = replay.details(root);
        (bytes32 net, bytes32 outbox, uint64 height, uint64 sourceTime, uint64 finalAt) = replay.checkpoint(root);
        require(net == s.networkId && outbox == s.outboxRoot && height == slot);
        require(sourceTime == s.nativeTime / 1000 && sourceTime < finalAt && finalAt == o.finalAt);
        require(o.commitment == keccak256(state) && o.version == 19);
        require(o.exportHash == s.tdhExportHash && o.exportAcc == s.tdhExportAcc);
    }

    function testInterruptedRelayPreservesFirstAcceptance() public {
        replayTo(9);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.latest(network);
        uint256 late = block.timestamp + 3 days;
        cpVm.warp(late);
        CheckpointReplay.Frame memory frame = frameAt(10);
        cpVm.prank(address(0x123));
        replay.relay(frame);
        bytes32 first = replay.latest(network);
        (,, uint64 h, uint64 source, uint64 accepted) = replay.checkpoint(first);
        require(h == 2 && source == (replay.START() + 2 * replay.SLOT()) / 1000 && accepted == late);
        cpVm.warp(late + 1 days);
        cpVm.prank(address(0x456));
        replay.relay(frame);
        require(replay.height() == 10 && replay.details(first).finalAt == accepted);
        replayTo(18);
        bytes32 stalled = replay.latest(network);
        require(replay.details(stalled).height == 10);
        replayTo(29);
        require(replay.latest(network) == stalled);
        replayTo(30);
        require(replay.details(replay.latest(network)).height == 22);
        require(replay.details(first).finalAt == accepted);
    }

    function testIncludedAndSupersededHeadsStayUnavailable() public {
        replayTo(8);
        bytes32 included = replay.head();
        (, bytes32 justified) = replay.current();
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.checkpoint(included);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.checkpoint(justified);
        // Height 12 is an epoch checkpoint. The stall leaves it out of the
        // exact checkpoints finalized by the time the replay reaches height 34.
        replayTo(12);
        bytes32 superseded = replay.head();
        replayTo(34);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.checkpoint(superseded);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.latest(bytes32(uint256(1)));
    }

    function testChangedNetworkParentAndOutboxFail() public {
        CheckpointReplay.Frame memory frame = frameAt(1);
        frame.state[32] ^= 0x01;
        cpVm.expectRevert(CheckpointReplay.WrongProfile.selector);
        replay.relay(frame);
        frame = frameAt(1);
        frame.header[56] ^= 0x01;
        cpVm.expectRevert(CheckpointReplay.WrongHeader.selector);
        replay.relay(frame);
        frame = frameAt(1);
        frame.state[15 * 32] ^= 0x01;
        cpVm.expectRevert(CheckpointReplay.WrongHeader.selector);
        replay.relay(frame);
        require(replay.height() == 0);
    }

    function testOmissionOrAlteredAggregateCannotAdvance() public {
        replayTo(1);
        CheckpointReplay.Frame memory frame = frameAt(2);
        frame.votes = new CheckpointReplay.Vote[](0);
        cpVm.expectRevert(CheckpointReplay.WrongVote.selector);
        replay.relay(frame);
        frame = frameAt(2);
        frame.votes[0].uncompressed[8] ^= 0x01;
        cpVm.expectRevert(CheckpointBls.InvalidPoint.selector);
        replay.relay(frame);
        frame = frameAt(2);
        frame.votes[0].keyIndices[0] = frame.votes[0].keyIndices[1];
        cpVm.expectRevert(CheckpointReplay.WrongVote.selector);
        replay.relay(frame);
        require(replay.height() == 1 && replay.previousWeight() == 0);
        replayTo(2);
        require(replay.previousWeight() > 0);
    }

    function testRevealAndAuthorizationAreBound() public {
        CheckpointReplay.Frame memory frame = frameAt(1);
        frame.randao[0] ^= 0x01;
        cpVm.expectRevert(CheckpointBls.InvalidPoint.selector);
        replay.relay(frame);
        replayTo(8);
        frame = frameAt(9);
        frame.auxiliary = new bytes[](0);
        cpVm.expectRevert(CheckpointReplay.WrongVote.selector);
        replay.relay(frame);
        require(replay.height() == 8);
    }

    function testProposerSignatureMustMatchBlock() public {
        CheckpointReplay.Frame memory frame = frameAt(1);
        // A changed results root still parses and alters the signed digest.
        frame.header[280] ^= 0x01;
        cpVm.expectRevert(CheckpointBls.BadSignature.selector);
        replay.relay(frame);
        require(replay.height() == 0);
    }

    function testRosterRequiresPriorCommitmentAndExactWeights() public {
        CheckpointReplay.Entry[] memory entries = rosterAt(1);
        cpVm.expectRevert(CheckpointReplay.WrongRoster.selector);
        replay.openRoster(20770, entries);
        replayTo(17);
        // Height 10 has announced the next roster, but only finalizes at 18.
        cpVm.expectRevert(CheckpointReplay.WrongRoster.selector);
        replay.openRoster(20770, entries);
        replayTo(23);
        CheckpointReplay.Frame memory frame = frameAt(24);
        cpVm.expectRevert(CheckpointReplay.WrongRoster.selector);
        replay.relay(frame);
        entries[0].weight++;
        cpVm.expectRevert(CheckpointReplay.WrongRoster.selector);
        replay.openRoster(20770, entries);
        replayTo(24);
        require(replay.height() == 24);
    }
}
