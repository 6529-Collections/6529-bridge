// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "../src/r19/ICheckpoints.sol";
import {ConsumptionRegister, IOutboxAdmissions} from "../src/r19/ConsumptionRegister.sol";
import {Outbox} from "../src/r19/Outbox.sol";
import {OutboxFixture} from "./OutboxFixture.sol";

interface OutboxVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }

    function etch(address target, bytes memory code) external;
    function warp(uint256 time) external;
    function roll(uint256 height) external;
    function prank(address caller) external;
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
}

/// Validator parity under fixed roots, test-only admissions and an assumed
/// NETWORK vote. Pranks substitute line callers. Only Consumed is emitted
/// by a real register here. Other logs check the input codec separately.
contract OutboxParityTest is ICheckpoints, IOutboxAdmissions {
    OutboxVm constant vm = OutboxVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 constant NETWORK = 0x0707070707070707070707070707070707070707070707070707070707070707;
    uint64 constant ACCEPTED = 1_800_000_000;
    address constant CLOSED = 0x0101010101010101010101010101010101010101;
    address constant OPEN = 0x0202020202020202020202020202020202020202;
    address constant GATEWAY = 0x0303030303030303030303030303030303030303;
    address constant ESCROW = 0x0404040404040404040404040404040404040404;
    address constant ALICE = 0x1111111111111111111111111111111111111111;
    address constant BOB = 0x2222222222222222222222222222222222222222;
    address constant RELAYER = 0x3333333333333333333333333333333333333333;
    mapping(bytes32 => bytes32) pins;

    function setUp() public {
        vm.etch(CLOSED, address(new ConsumptionRegister(this, NETWORK, this)).code);
        vm.etch(OPEN, address(new ConsumptionRegister(this, NETWORK, IOutboxAdmissions(address(0)))).code);
        vm.warp(ACCEPTED);
    }

    function checkpoint(bytes32 blockRoot) external view returns (bytes32, bytes32, uint64, uint64, uint64) {
        require(pins[blockRoot] != 0);
        return (NETWORK, pins[blockRoot], 100, ACCEPTED, ACCEPTED);
    }

    function latest(bytes32) external pure returns (bytes32) {
        revert();
    }

    function admitted(address register, address line, bytes32, uint16 kind) external pure returns (bool) {
        return register == CLOSED && ((line == GATEWAY && kind == 3) || (line == ESCROW && kind == 4));
    }

    function consume(string memory key, uint16 kind) private returns (OutboxVm.Log memory) {
        (Outbox.Entry memory e, Outbox.Proof memory p, bytes32 root, bytes memory payload, bytes32 id) =
            OutboxFixture.load(key);
        require(e.kind == kind);
        pins[p.blockRoot] = root;
        vm.recordLogs();
        vm.prank(e.line);
        require(ConsumptionRegister(e.register).consume(e, p, keccak256(payload), RELAYER) == id);
        OutboxVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 1 && logs[0].topics.length == 1 && logs[0].data.length == 128);
        return logs[0];
    }

    function testMintAndWithdrawConsumedBytes() public {
        vm.roll(OutboxFixture.eventBlock("Consumed"));
        OutboxVm.Log memory mint = consume(".entries[0]", 3);
        OutboxFixture.checkCarried("Consumed", 1, mint.emitter, mint.topics, mint.data);
        vm.roll(OutboxFixture.eventBlock("ConsumedWithdraw"));
        OutboxVm.Log memory withdrawal = consume(".entries[1]", 4);
        OutboxFixture.checkCarried("ConsumedWithdraw", 1, withdrawal.emitter, withdrawal.topics, withdrawal.data);
    }

    function testCallAtOddCountAndLaterRoot() public {
        vm.warp(ACCEPTED + 7 days);
        OutboxVm.Log memory log = consume(".entries[2]", 1);
        (Outbox.Entry memory e, Outbox.Proof memory p, bytes32 root,, bytes32 id) = OutboxFixture.load(".later");
        require(e.index == 2 && p.count == 4 && root == this.openPath(id, e.index, p));
        require(keccak256(log.data) == keccak256(abi.encode(e.line, e.index, id, RELAYER)));
    }

    function openPath(bytes32 id, uint64 index, Outbox.Proof calldata p) external pure returns (bytes32) {
        return Outbox.root(id, index, p);
    }

    function testVoidEntry() public {
        consume(".entries[3]", 2);
    }

    function testEscrowAndGatewayEventEncoding() public view {
        bytes32[] memory topics = new bytes32[](2);
        topics[0] = keccak256("Deposited(uint64,uint128,uint8,bytes32,uint64,address)");
        topics[1] = bytes32(uint256(1));
        OutboxFixture.checkCarried("Deposited", 4, ESCROW, topics, abi.encode(100, 2, ALICE, 50500, ALICE));
        topics[1] = bytes32(uint256(2));
        OutboxFixture.checkCarried("SkippedDeposit", 4, ESCROW, topics, abi.encode(10, 2, ALICE, 50504, ALICE));
        topics[0] = keccak256("DepositRefunded(uint256)");
        OutboxFixture.checkCarried("DepositRefunded", 4, ESCROW, topics, "");
        topics[0] = keccak256("Burned(uint64,uint8,uint128,uint8,bytes32,address)");
        topics[1] = bytes32(uint256(1));
        OutboxFixture.checkCarried("Burned", 3, GATEWAY, topics, abi.encode(2, 15, 2, BOB, BOB));
    }
}
