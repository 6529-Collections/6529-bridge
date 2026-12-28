// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PaidNetworkFixture} from "./PaidNetworkFixture.sol";
import {CheckpointReplay} from "./CheckpointReplay.sol";
import {CheckpointBls} from "./CheckpointBls.sol";

contract PaidNetworkReplayTest is PaidNetworkFixture {
    function setUp() public {
        loadPaidHistory();
    }

    function testSignedNetworkHistory() public {
        checkSignedHistory();
    }

    function testCallAppearsOnlyAtExactCheckpoint() public {
        replayThroughSlot(442);
        bytes32 action = replay.head();
        replayThroughSlot(449);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        replay.checkpoint(action);
        require(replay.details(replay.latest(replay.NETWORK())).outbox == 0);
        replayThroughSlot(450);
        bytes32 id = cpVm.parseJsonBytes32(historyJson, ".outboxIds[0]");
        require(replay.latest(replay.NETWORK()) == action);
        require(replay.details(action).outbox == keccak256(abi.encode(keccak256("6529.OutboxRoot.v2"), 1, id)));
    }

    function testNetworkSchedule() public view {
        checkScheduleEntries();
    }

    function testSystemItemNeedsEntireAttestation() public {
        replayThroughSlot(435);
        CheckpointReplay.Frame memory frame = frameAt(436);
        frame.auxiliary[0][155] = 0x1f;
        cpVm.expectRevert(CheckpointReplay.WrongHeader.selector);
        replay.relay(frame);
        frame = frameAt(436);
        frame.auxiliary[0][42] ^= 0x01;
        cpVm.expectRevert(CheckpointBls.BadSignature.selector);
        replay.relay(frame);
        frame = frameAt(436);
        frame.auxiliary = new bytes[](0);
        cpVm.expectRevert(CheckpointReplay.WrongVote.selector);
        replay.relay(frame);
        require(replay.height() == 11);
    }
}
