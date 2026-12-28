// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {EscrowSetup} from "./Escrow.t.sol";
import {Outbox} from "../../src/r19/Outbox.sol";
import {GatewaySetup} from "./Gateway.t.sol";
import {GatewayToken} from "../../src/r19/Gateway.sol";

/// The offline reader uses the raw logs in Forge JSON. Each group of calls
/// stands for one block, with no other transactions and a synthetic clock.
contract ReturnEventsTest is GatewaySetup {
    function testReturnLogs() public {
        vm.recordLogs();
        GatewayToken token = _activate();
        require(vm.getRecordedLogs().length == 3);

        vm.recordLogs();
        vm.roll(101);
        vm.warp(entry.expiresAt - 12);
        vm.prank(relayer);
        gateway.execute(entry, path, backing, 1, recipient, 100);
        _transfer();
        require(vm.getRecordedLogs().length == 3);

        vm.recordLogs();
        vm.roll(102);
        vm.warp(entry.expiresAt);
        vm.prank(burner, burner);
        gateway.burnToReturn(15);
        require(vm.getRecordedLogs().length == 2);
        require(token.balanceOf(recipient) == 60 && token.balanceOf(burner) == 25 && token.totalSupply() == 85);
    }
}

/// Separate single-entry history. The validator must reproduce the exact
/// withdrawal after ingesting the deposit emitted by this escrow.
contract EscrowReturnEventsTest is EscrowSetup {
    bytes32 private constant WITHDRAWAL = keccak256("test ETH withdrawal block");

    function checkpoint(bytes32 root) public view override returns (bytes32, bytes32, uint64, uint64, uint64) {
        if (root == WITHDRAWAL && outbox[root] != 0) return (NETWORK, outbox[root], 202, TIME + 2000, TIME + 2012);
        return super.checkpoint(root);
    }

    function setUp() public {
        prepare(address(0));
    }

    function testEscrowReturnLogs() public {
        vm.warp(TIME + 1200);
        vm.recordLogs();
        escrow.activate(admission(".admission"));
        require(vm.getRecordedLogs().length == 3);

        vm.roll(100);
        vm.warp(TIME + 1212);
        vm.recordLogs();
        deposit(100);
        require(vm.getRecordedLogs().length == 1 && escrow.owed() == 100);

        Outbox.Entry memory e;
        e.kind = 4;
        e.issuerKind = 3;
        e.issuer = issuer;
        e.line = ESCROW;
        e.register = CLOSED;
        e.notBefore = TIME + 2000;
        e.expiresAt = e.notBefore + 7 days;
        e.origin = keccak256("test ETH withdrawal");
        e.policyHash = keccak256(abi.encode(keccak256("6529.ProtocolRule.v1"), keccak256("BRIDGE_LINE"), bytes32(0)));
        e.dataHash = keccak256(abi.encode(keccak256("6529.OutboxWithdraw.v1"), issuer, uint64(1), BOB, uint128(15)));
        Outbox.Proof memory p;
        p.count = 1;
        p.blockRoot = WITHDRAWAL;
        // Single-entry root from tools/r19/return_events/escrow.rs.
        outbox[p.blockRoot] = 0x344c68ca7318bdfd18c58020a8e6bcedafb4d06df3b1a9eb6ff96b1c2d266d8f;

        vm.roll(102);
        vm.warp(TIME + 2012);
        vm.recordLogs();
        vm.prank(RELAYER);
        escrow.withdraw(e, p, 1, BOB, 15);
        require(vm.getRecordedLogs().length == 2 && register.consumed(ESCROW, 0));
        require(BOB.balance == 15 && ESCROW.balance == 85 && escrow.owed() == 85 && escrow.reserved() == 0);
    }
}
