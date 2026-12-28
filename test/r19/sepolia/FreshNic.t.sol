// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {FreshNic} from "./FreshNic.sol";
import {SepoliaStream} from "./SepoliaStream.sol";
import {CheckedScheduleFixture} from "../CheckedScheduleFixture.sol";
import {IdentityReader} from "../../../src/r19/IdentityReader.sol";

interface ClockVm {
    function chainId(uint256) external;
    function warp(uint256) external;
}

contract FreshNicTest is CheckedScheduleFixture {
    SepoliaStream private feed;
    FreshNic private app;
    ClockVm private constant clock = ClockVm(address(cpVm));
    uint64 private constant START = 1800000000;

    function setUp() public {
        loadCheckedHistory();
        clock.chainId(11155111);
        clock.warp(START);
        feed = new SepoliaStream();
        replay = feed;
        app = new FreshNic(feed, START);
        feed.openRoster(20787, rosterAt(0));
        for (uint64 slot = 432; slot <= 464; ++slot) {
            if (slot == 456) feed.openRoster(20788, rosterAt(1));
            feed.relay(frameAt(slot));
        }
    }

    function proof(uint64 h) private view returns (IdentityReader.Proofs memory) {
        string memory path = string.concat(".blocks[", cpVm.toString(h - 8), "].proofs.");
        return IdentityReader.Proofs(
            cpVm.parseJsonBytes(historyJson, string.concat(path, "binding")),
            cpVm.parseJsonBytes(historyJson, string.concat(path, "principal")),
            cpVm.parseJsonBytes(historyJson, string.concat(path, "nic"))
        );
    }

    function testLatePublicationCannotExtendTheDeadline() public {
        bytes32 root = feed.latest(feed.NETWORK());
        IdentityReader.Proofs memory data = proof(32);
        uint64 scheduled = START + 24 * 8;
        clock.warp(scheduled - 1);
        cpVm.expectRevert(FreshNic.FutureCheckpoint.selector);
        app.observe(root, 32, data);
        clock.warp(scheduled + 180);
        app.observe(root, 32, data);
        (uint64 h, int128 nic, bool qualifies) = app.atTip();
        require(h == 32 && nic == 31 && qualifies && app.scheduledAt() == scheduled);
        clock.warp(scheduled + 181);
        cpVm.expectRevert(FreshNic.Expired.selector);
        app.atTip();
        FreshNic second = new FreshNic(feed, START);
        cpVm.expectRevert(FreshNic.Expired.selector);
        second.observe(root, 32, data);
    }

    function testNewProofRequiredAfterRecovery() public {
        bytes32 root = feed.latest(feed.NETWORK());
        clock.warp(START + 32 * 8);
        app.observe(root, 32, proof(32));
        clock.warp(START + 24 * 8 + 181);
        cpVm.expectRevert(FreshNic.Expired.selector);
        app.atTip();
        feed.relay(frameAt(465));
        feed.relay(frameAt(466));
        cpVm.expectRevert(FreshNic.WrongObservation.selector);
        app.atTip();
        IdentityReader.Proofs memory oldProof = proof(32);
        cpVm.expectRevert(FreshNic.WrongObservation.selector);
        app.observe(root, 32, oldProof);
        app.observe(feed.latest(feed.NETWORK()), 34, proof(34));
        (uint64 h, int128 nic, bool qualifies) = app.atTip();
        require(h == 34 && nic == 30 && !qualifies);
        clock.warp(START + 26 * 8 + 181);
        cpVm.expectRevert(FreshNic.Expired.selector);
        app.atTip();
    }
}
