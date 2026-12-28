// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {SepoliaStream, SepoliaNic} from "./SepoliaStream.sol";
import {CheckedScheduleFixture} from "../CheckedScheduleFixture.sol";
import {CheckpointReplay} from "../CheckpointReplay.sol";
import {IdentityReader} from "../../../src/r19/IdentityReader.sol";

interface StreamVm {
    function chainId(uint256) external;
    function prank(address) external;
}

contract SepoliaStreamTest is CheckedScheduleFixture {
    SepoliaStream private feed;
    SepoliaNic private app;
    StreamVm private constant vmStream = StreamVm(address(cpVm));

    function setUp() public {
        loadCheckedHistory();
        cpVm.expectRevert(CheckpointReplay.WrongProfile.selector);
        new SepoliaStream();
        vmStream.chainId(11155111);
        feed = new SepoliaStream();
        replay = feed;
        app = new SepoliaNic(feed);
        feed.openRoster(20787, rosterAt(0));
    }

    function proof(uint64 h) private view returns (IdentityReader.Proofs memory) {
        string memory path = string.concat(".blocks[", cpVm.toString(h - 8), "].proofs.");
        return IdentityReader.Proofs(
            cpVm.parseJsonBytes(historyJson, string.concat(path, "binding")),
            cpVm.parseJsonBytes(historyJson, string.concat(path, "principal")),
            cpVm.parseJsonBytes(historyJson, string.concat(path, "nic"))
        );
    }

    function testOnlyPublisherCanChooseTestBranch() public {
        CheckpointReplay.Frame memory f = frameAt(432);
        vmStream.prank(address(0xabcd));
        cpVm.expectRevert(CheckpointReplay.WrongProfile.selector);
        feed.relay(f);
        cpVm.expectRevert(CheckpointReplay.WrongProfile.selector);
        feed.relayBatch(new CheckpointReplay.Frame[](0));
        cpVm.expectRevert(CheckpointReplay.WrongProfile.selector);
        feed.relayBatch(new CheckpointReplay.Frame[](7));
        feed.relay(f);
        require(feed.height() == 8);
    }

    function testDecisionExpiresAtNextCheckpoint() public {
        for (uint64 i = 432; i <= 464; ++i) {
            if (i == 456) feed.openRoster(20788, rosterAt(1));
            feed.relay(frameAt(i));
        }
        bytes32 first = feed.latest(feed.NETWORK());
        IdentityReader.Proofs memory beforeUpdate = proof(32);
        app.observe(first, 32, beforeUpdate);
        (uint64 h, int128 nic, bool qualifies) = app.atTip();
        require(h == 32 && nic == 31 && qualifies);
        feed.relay(frameAt(465));
        feed.relay(frameAt(466));
        cpVm.expectRevert(SepoliaNic.WrongObservation.selector);
        app.atTip();
        cpVm.expectRevert(SepoliaNic.WrongObservation.selector);
        app.observe(first, 32, beforeUpdate);
        bytes32 next = feed.latest(feed.NETWORK());
        app.observe(next, 34, proof(34));
        (h, nic, qualifies) = app.atTip();
        require(h == 34 && nic == 30 && !qualifies);
    }
}
