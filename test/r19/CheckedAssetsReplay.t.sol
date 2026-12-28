// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckedAssetsFixture} from "./CheckedAssetsFixture.sol";
import {CheckpointReplay} from "./CheckpointReplay.sol";

contract CheckedAssetsReplayTest is CheckedAssetsFixture {
    function setUp() public {
        loadAssetsHistory();
    }

    function testSignedAssetHistory() public {
        checkSignedHistory();
    }

    function testSecondRule19Activation() public view {
        checkSchedulePrefix(19, replay.scheduleAt(455));
        checkSchedulePrefix(20, replay.scheduleAt(456));
    }

    function testEarlierScheduleStopsAtActivation() public {
        replayThroughSlot(455);
        replay.openRoster(20788, rosterAt(1));
        CheckpointReplay.Frame memory frame = frameAt(456);
        bytes32 prior = replay.scheduleAt(455);
        for (uint256 i; i < 32; ++i) {
            frame.state[17 * 32 + i] = prior[i];
        }
        cpVm.expectRevert(CheckpointReplay.WrongProfile.selector);
        replay.relay(frame);
    }

    function testAssetEventsMatchSignedHead() public {
        replayThroughSlot(465);
        CheckpointReplay.Frame memory frame = frameAt(466);
        // Last byte of the first event payload, keeping all lengths intact.
        frame.auxiliary[0][139] ^= 0x01;
        cpVm.expectRevert(CheckpointReplay.WrongHeader.selector);
        replay.relay(frame);
        require(replay.height() == 41);
        replayThroughSlot(466);
    }

    function testBothOutboxEntriesSurviveStall() public {
        replayThroughSlot(472);
        bytes32 afterBurn = replay.head();
        replayThroughSlot(479);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.checkpoint(afterBurn);
        replayThroughSlot(480);
        require(replay.latest(replay.NETWORK()) == afterBurn);
        bytes32 mint = cpVm.parseJsonBytes32(historyJson, ".outboxIds[0]");
        bytes32 release = cpVm.parseJsonBytes32(historyJson, ".outboxIds[1]");
        bytes32 top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), mint, release));
        bytes32 outbox = keccak256(abi.encode(keccak256("6529.OutboxRoot.v2"), 2, top));
        require(replay.details(afterBurn).outbox == outbox);
        replayThroughSlot(482);
        bytes32 settled = replay.head();
        replayThroughSlot(489);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.checkpoint(settled);
        replayThroughSlot(490);
        require(replay.latest(replay.NETWORK()) == settled);
        require(replay.details(settled).outbox == outbox);
    }

    function testMintCheckpoint() public {
        replayThroughSlot(458);
        bytes32 mint = replay.head();
        replayThroughSlot(465);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.checkpoint(mint);
        require(replay.details(replay.latest(replay.NETWORK())).outbox == 0);
        replayThroughSlot(466);
        bytes32 id = cpVm.parseJsonBytes32(historyJson, ".outboxIds[0]");
        require(replay.latest(replay.NETWORK()) == mint);
        require(replay.details(mint).outbox == keccak256(abi.encode(keccak256("6529.OutboxRoot.v2"), 1, id)));
    }
}
