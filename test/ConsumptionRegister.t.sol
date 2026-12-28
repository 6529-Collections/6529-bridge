// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "../src/r19/ICheckpoints.sol";
import {ConsumptionRegister, IOutboxAdmissions} from "../src/r19/ConsumptionRegister.sol";
import {Outbox} from "../src/r19/Outbox.sol";

interface RegisterVm {
    function warp(uint256 time) external;
    function roll(uint256 height) external;
    function chainId(uint256 id) external;
    function prank(address caller) external;
    function expectRevert(bytes4 selector) external;
    function expectRevert() external;
}

/// Test-only line. Its target stands in for an application that can fail.
contract RegisterLine {
    uint256 public executions;
    error ExecutionFailed();

    function execute(Outbox.Entry calldata e, Outbox.Proof calldata proof, bytes calldata payload, bool fail)
        external
        returns (bytes32 id)
    {
        id = ConsumptionRegister(e.register).consume(e, proof, keccak256(payload), msg.sender);
        executions++;
        if (fail) revert ExecutionFailed();
    }
}

/// Each test supplies its own roots and admissions. This fixture cannot
/// establish finality, source execution, admission or delivery to the source.
contract ConsumptionRegisterTest is ICheckpoints, IOutboxAdmissions {
    RegisterVm constant vm = RegisterVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 constant NETWORK = keccak256("local register fixture");
    bytes32 constant ISSUER = keccak256("line issuer");
    uint64 constant ACCEPTED = 1_800_000_000;
    ConsumptionRegister open;
    ConsumptionRegister closed;
    RegisterLine first;
    RegisterLine second;

    struct Pin {
        bytes32 network;
        bytes32 root;
        uint64 finalAt;
    }

    mapping(bytes32 => Pin) pins;
    error UnknownRoot();

    function setUp() public {
        open = new ConsumptionRegister(this, NETWORK, IOutboxAdmissions(address(0)));
        closed = new ConsumptionRegister(this, NETWORK, this);
        first = new RegisterLine();
        second = new RegisterLine();
        vm.warp(ACCEPTED);
        vm.roll(100);
    }

    function checkpoint(bytes32 blockRoot) external view returns (bytes32, bytes32, uint64, uint64, uint64) {
        Pin memory p = pins[blockRoot];
        if (p.root == 0) revert UnknownRoot();
        return (p.network, p.root, 1, ACCEPTED - 100, p.finalAt);
    }

    function latest(bytes32) external pure returns (bytes32) {
        revert UnknownRoot();
    }

    function admitted(address register, address line, bytes32 issuer, uint16 kind) external view returns (bool) {
        return register == address(closed) && issuer == ISSUER
            && ((line == address(first) && kind == 3) || (line == address(second) && kind == 4));
    }

    function entry(ConsumptionRegister register, RegisterLine line, uint16 kind)
        private
        pure
        returns (Outbox.Entry memory e)
    {
        e.register = address(register);
        e.line = address(line);
        e.kind = kind;
        e.issuerKind = 3;
        e.issuer = ISSUER;
        e.dataHash = keccak256("test");
        e.notBefore = ACCEPTED;
        e.expiresAt = ACCEPTED + 8 days;
    }

    // The first and later pins cover the same index. The latter adds a sibling.
    function pin(Outbox.Entry memory e, bool later) private returns (Outbox.Proof memory p) {
        bytes32 top = Outbox.entryId(NETWORK, 31337, e);
        p.count = later ? 2 : 1;
        p.siblings = new bytes32[](p.count - 1);
        if (later) {
            p.siblings[0] = keccak256("second leaf");
            top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), top, p.siblings[0]));
        }
        bytes32 root = keccak256(abi.encode(keccak256("6529.OutboxRoot.v2"), p.count, top));
        p.blockRoot = keccak256(abi.encode("block", root));
        pins[p.blockRoot] = Pin(NETWORK, root, later ? ACCEPTED + 1 : ACCEPTED);
    }

    function testRetryAfterFailureAndReplayAtLaterRoot() public {
        Outbox.Entry memory e = entry(open, first, 1);
        Outbox.Proof memory p = pin(e, false);
        Outbox.Proof memory later = pin(e, true);
        vm.prank(address(1));
        vm.expectRevert(RegisterLine.ExecutionFailed.selector);
        first.execute(e, p, "test", true);
        require(!open.consumed(address(first), 0) && open.nextBlock() == 0 && first.executions() == 0);
        vm.prank(address(2));
        bytes32 id = first.execute(e, p, "test", false);
        require(id == Outbox.entryId(NETWORK, 31337, e) && open.consumed(address(first), 0));
        vm.roll(104);
        vm.warp(ACCEPTED + 1);
        vm.prank(address(1));
        vm.expectRevert(ConsumptionRegister.AlreadyConsumed.selector);
        first.execute(e, later, "test", false);
        require(first.executions() == 1);
    }

    function testNoticeUsesAcceptanceOfSpecificRoot() public {
        Outbox.Entry memory e = entry(open, first, 1);
        e.noticeSec = 7 days;
        Outbox.Proof memory p = pin(e, false);
        Outbox.Proof memory later = pin(e, true);
        vm.warp(ACCEPTED + 7 days - 1);
        vm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        first.execute(e, p, "test", false);
        vm.warp(ACCEPTED + 7 days);
        vm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        first.execute(e, later, "test", false);
        first.execute(e, p, "test", false);
    }

    function testStartAndExclusiveExpiry() public {
        Outbox.Entry memory e = entry(closed, first, 3);
        e.notBefore += 2;
        Outbox.Proof memory p = pin(e, false);
        vm.warp(e.notBefore - 1);
        vm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        first.execute(e, p, "test", false);
        vm.warp(e.notBefore);
        first.execute(e, p, "test", false);
        vm.roll(102);
        e = entry(closed, second, 4);
        p = pin(e, false);
        vm.warp(e.expiresAt);
        vm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        second.execute(e, p, "test", false);
        require(!closed.consumed(address(second), 0));
    }

    function testCallerPayloadAndCommittedFields() public {
        Outbox.Entry memory e = entry(open, first, 1);
        Outbox.Proof memory p = pin(e, false);
        vm.expectRevert(ConsumptionRegister.InvalidEntry.selector);
        second.execute(e, p, "test", false);
        vm.expectRevert(ConsumptionRegister.InvalidEntry.selector);
        first.execute(e, p, "substitute", false);
        vm.expectRevert(ConsumptionRegister.WrongRegister.selector);
        closed.consume(e, p, e.dataHash, address(1));
        e.issuer = 0;
        vm.expectRevert(ConsumptionRegister.InvalidProof.selector);
        first.execute(e, p, "test", false);
        e.issuer = ISSUER;
        e.kind = 2;
        vm.expectRevert(ConsumptionRegister.InvalidProof.selector);
        first.execute(e, p, "test", false);
        e.kind = 1;
        e.index = 1;
        vm.expectRevert(Outbox.InvalidCount.selector);
        first.execute(e, p, "test", false);
    }

    function testDestinationAndCheckpointBinding() public {
        Outbox.Entry memory e = entry(open, first, 1);
        Outbox.Proof memory p = pin(e, false);
        vm.chainId(1);
        vm.expectRevert(ConsumptionRegister.WrongDestination.selector);
        first.execute(e, p, "test", false);
        vm.chainId(31337);
        pins[p.blockRoot].network = bytes32(uint256(9));
        vm.expectRevert(ConsumptionRegister.InvalidProof.selector);
        first.execute(e, p, "test", false);
        p.blockRoot = 0;
        vm.expectRevert(UnknownRoot.selector);
        first.execute(e, p, "test", false);
    }

    function testProofShapeAndDepth() public {
        Outbox.Entry memory e = entry(open, first, 1);
        Outbox.Proof memory p = pin(e, false);
        p.count = (1 << 32) + 1;
        vm.expectRevert(Outbox.InvalidCount.selector);
        first.execute(e, p, "test", false);
        p.count = 2;
        vm.expectRevert();
        first.execute(e, p, "test", false);
        p.count = 1;
        p.siblings = new bytes32[](1);
        vm.expectRevert();
        first.execute(e, p, "test", false);
        p = pin(e, true);
        p.siblings[0] = 0;
        vm.expectRevert(ConsumptionRegister.InvalidProof.selector);
        first.execute(e, p, "test", false);
    }

    function testRoleAndAdmission() public {
        Outbox.Entry memory e = entry(open, first, 3);
        Outbox.Proof memory p = pin(e, false);
        vm.expectRevert(ConsumptionRegister.WrongRegister.selector);
        first.execute(e, p, "test", false);
        e = entry(closed, first, 1);
        p = pin(e, false);
        vm.expectRevert(ConsumptionRegister.WrongRegister.selector);
        first.execute(e, p, "test", false);
        e = entry(closed, first, 4);
        p = pin(e, false);
        vm.expectRevert(ConsumptionRegister.NotAdmitted.selector);
        first.execute(e, p, "test", false);
        e.kind = 3;
        e.issuerKind = 1;
        p = pin(e, false);
        vm.expectRevert(ConsumptionRegister.NotAdmitted.selector);
        first.execute(e, p, "test", false);
    }

    function pace(ConsumptionRegister register, uint16 kind, uint256 delay) private {
        Outbox.Entry memory e = entry(register, first, kind);
        first.execute(e, pin(e, false), "test", false);
        e = entry(register, second, kind + 1);
        e.index = 1;
        bytes32 id = Outbox.entryId(NETWORK, 31337, e);
        bytes32[] memory path = new bytes32[](1);
        path[0] = Outbox.entryId(NETWORK, 31337, entry(register, first, kind));
        bytes32 top = keccak256(abi.encode(keccak256("6529.MerkleNode.v1"), path[0], id));
        bytes32 root = keccak256(abi.encode(keccak256("6529.OutboxRoot.v2"), 2, top));
        pins[root] = Pin(NETWORK, root, ACCEPTED);
        Outbox.Proof memory p = Outbox.Proof(root, 2, path);
        vm.roll(100 + delay - 1);
        vm.expectRevert(ConsumptionRegister.TooSoon.selector);
        second.execute(e, p, "test", false);
        vm.roll(100 + delay);
        second.execute(e, p, "test", false);
    }

    function testClosedPaceAcrossLines() public {
        pace(closed, 3, 2);
    }

    function testOpenPaceAcrossLines() public {
        pace(open, 1, 4);
    }
}
