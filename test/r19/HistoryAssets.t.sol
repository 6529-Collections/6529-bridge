// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {HistoryOutbox} from "./HistoryOutbox.sol";
import {CheckpointReplay} from "./CheckpointReplay.sol";
import {AssetFixture, HistoryAssetVm} from "./AssetFixture.sol";
import {BridgeAdmissions} from "../../src/r19/BridgeAdmissions.sol";
import {ConsumptionRegister} from "../../src/r19/ConsumptionRegister.sol";
import {GatewayToken} from "../../src/r19/Gateway.sol";
import {Outbox} from "../../src/r19/Outbox.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {OutboxFixture} from "../OutboxFixture.sol";

/// Signed synthetic history. The test installs local code at the listed
/// addresses and trusts the starting pin, branch choice and source execution.
/// Height two already includes a synthetic deposit. Reproducing that event
/// after admission checks its bytes, without proving Ethereum ingestion.
/// The validator processes matching Consumed events on a fork of height
/// four. These events do not advance the signed history.
contract HistoryAssetsTest is HistoryOutbox, AssetFixture {
    bytes32 private h2;
    bytes32 private h4;

    function setUp() public {
        loadOutbox();
        h2 = cpVm.parseJsonBytes32(assetJson, ".h2.root");
        h4 = cpVm.parseJsonBytes32(assetJson, ".h4.root");
        bytes32 lockId = cpVm.parseJsonBytes32(assetJson, ".h2.gateway.lineId");
        bytes32 escrowId = cpVm.parseJsonBytes32(assetJson, ".h2.escrow.lineId");
        installAssets(new BridgeAdmissions(replay, replay.NETWORK()), lockId, escrowId);
        vm.roll(99);
    }

    function admitAndDeposit() private {
        BridgeAdmissions.Proof memory lock = admission(assetJson, ".h2.gateway", h2);
        BridgeAdmissions.Proof memory eth = admission(assetJson, ".h2.escrow", h2);
        replayTo(8);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        gateway.activate(lock);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        escrow.activate(eth);

        replayTo(10);
        require(replay.latest(replay.NETWORK()) == h2);
        gateway.activate(lock);
        escrow.activate(eth);
        require(admissions.admitted(address(closed), address(gateway), gateway.lineId(), 3));
        require(admissions.admitted(address(closed), address(escrow), escrow.lineId(), 4));

        vm.roll(100);
        vm.deal(ALICE, 100);
        vm.recordLogs();
        vm.prank(ALICE, ALICE);
        escrow.deposit{value: 100}();
        HistoryAssetVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 1 && OutboxFixture.eventBlock("Deposited") == block.number);
        OutboxFixture.checkCarried("Deposited", 4, logs[0].emitter, logs[0].topics, logs[0].data);
        require(address(escrow).balance == 100 && escrow.owed() == 100);
    }

    function checkConsumption(Outbox.Entry memory e, bytes32 id) private {
        HistoryAssetVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 2 && logs[0].emitter == address(closed));
        require(logs[0].topics.length == 1 && logs[0].topics[0] == ConsumptionRegister.Consumed.selector);
        require(keccak256(logs[0].data) == keccak256(abi.encode(e.line, e.index, id, RELAYER)));
        require(closed.consumed(e.line, e.index));
        string memory path = string.concat(".returns[", cpVm.toString(e.index), "]");
        require(block.number == cpVm.parseJsonUint(assetJson, string.concat(path, ".blockNumber")));
        OutboxFixture.checkCarriedIn(assetJson, path, 1, logs[0].emitter, logs[0].topics, logs[0].data);
    }

    function mint() private {
        (Outbox.Entry memory e, Outbox.Proof memory p, bytes32 id) = opening(0, h4);
        bytes memory line = cpVm.parseJsonBytes(assetJson, ".h4.gateway.lineProof");
        bytes memory old = cpVm.parseJsonBytes(assetJson, ".h2.gateway.lineProof");
        vm.roll(101);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        gateway.execute(e, p, line, 1, ALICE, 100);

        replayTo(12);
        require(replay.latest(replay.NETWORK()) == h4);
        (, bytes32 root2, uint64 height2, uint64 time,) = replay.checkpoint(h2);
        (, bytes32 root4, uint64 height4,,) = replay.checkpoint(h4);
        require(height2 == 2 && height4 == 4 && root2 == root4);
        require(e.notBefore == time && e.expiresAt == time + 7 days);
        uint128 locked = this.backing(h4, gateway.lineId(), line, cpVm.parseJsonBytes(assetJson, ".h4.lockProof"));
        require(locked == 100);
        cpVm.expectRevert(StateProof.WrongBlock.selector);
        gateway.execute(e, p, old, 1, ALICE, 100);
        require(!closed.consumed(e.line, e.index) && closed.nextBlock() == 0);

        vm.recordLogs();
        cpVm.prank(RELAYER);
        gateway.execute(e, p, line, 1, ALICE, 100);
        checkConsumption(e, id);
        GatewayToken token = gateway.token();
        require(token.totalSupply() == locked && token.balanceOf(ALICE) == 100);

        // The same leaf also opens at height two. A different relay and
        // checkpoint cannot make it spendable again.
        p.blockRoot = h2;
        cpVm.expectRevert(ConsumptionRegister.AlreadyConsumed.selector);
        cpVm.prank(BOB);
        gateway.execute(e, p, old, 1, ALICE, 100);
        require(token.totalSupply() == locked);
    }

    function withdraw() private {
        (Outbox.Entry memory e, Outbox.Proof memory p, bytes32 id) = opening(1, h4);
        bytes memory line = cpVm.parseJsonBytes(assetJson, ".h4.escrow.lineProof");
        uint128 held = this.backing(h4, escrow.lineId(), line, cpVm.parseJsonBytes(assetJson, ".h4.holdProof"));
        require(held == 15);
        (,,, uint64 time,) = replay.checkpoint(h2);
        require(e.notBefore == time && e.expiresAt == time + 7 days);
        vm.roll(102);
        cpVm.expectRevert(ConsumptionRegister.TooSoon.selector);
        escrow.withdraw(e, p, 2, BOB, held);
        require(!closed.consumed(e.line, e.index) && escrow.owed() == 100);

        vm.roll(103);
        uint256 beforeBalance = BOB.balance;
        vm.recordLogs();
        cpVm.prank(RELAYER);
        escrow.withdraw(e, p, 2, BOB, held);
        checkConsumption(e, id);
        require(BOB.balance == beforeBalance + held && escrow.owed() == 85);
        require(address(escrow).balance == 85 && escrow.reserved() == 0);

        vm.roll(105);
        p.blockRoot = h2;
        cpVm.expectRevert(ConsumptionRegister.AlreadyConsumed.selector);
        cpVm.prank(ALICE);
        escrow.withdraw(e, p, 2, BOB, held);
        require(BOB.balance == beforeBalance + held && escrow.owed() == 85);
    }

    function testBothAssetLinesFromSignedHistory() external {
        admitAndDeposit();
        mint();
        withdraw();
    }
}
