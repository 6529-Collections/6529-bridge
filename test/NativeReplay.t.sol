// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeInbox, ActionProof} from "../src/NativeInbox.sol";
import {NativeFinality} from "../src/NativeFinality.sol";
import {EthereumAccount} from "../src/EthereumAccount.sol";
import {ReplayToken} from "./ReplayToken.sol";

interface RehearsalVm {
    function etch(address, bytes calldata) external;
    function warp(uint256) external;
    function chainId(uint256) external;
    function deal(address, uint256) external;
    function prank(address) external;
    function getCode(string calldata) external view returns (bytes memory);
    function toString(uint256) external pure returns (string memory);
    function readFileBinary(string calldata) external view returns (bytes memory);
    function expectRevert() external;
    function expectRevert(bytes4) external;
}

contract NativeReplayTest {
    RehearsalVm constant vm = RehearsalVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    address constant TARGET = 0x4242424242424242424242424242424242424242;
    address constant RELAYER = address(0xF00D);
    EthereumAccount constant account = EthereumAccount(payable(0x0909090909090909090909090909090909090909));
    ReplayToken constant token = ReplayToken(0x3333333333333333333333333333333333333333);
    NativeInbox inbox;
    bytes32 constant PIN = 0x69ed0da0e057a0ede889e8272e99bf98e30bf440298eedd3ba9bea78992870c7;
    bytes32 constant LAST = 0xc79604d522d35cf6f1ffcc12111455613be1530a6417f9d37628d79ba2b5e0ed;

    function load(string memory name) internal view returns (bytes memory) {
        return vm.readFileBinary(string.concat("fixtures/native-", name, ".abi"));
    }

    function setUp() public {
        (NativeFinality.Anchor memory a, bytes32 tip) = abi.decode(load("anchor"), (NativeFinality.Anchor, bytes32));
        require(tip == PIN);
        bytes memory init = bytes.concat(vm.getCode("NativeInbox.sol:NativeInbox"), abi.encode(a, PIN));
        address instance;
        assembly ("memory-safe") { instance := create(0, add(init, 32), mload(init)) }
        require(instance != address(0), "bootstrap");
        inbox = NativeInbox(instance);
        // Only the two addresses hard-coded by the synthetic source need VM placement.
        vm.etch(address(account), address(new EthereumAccount(inbox)).code);
        vm.etch(address(token), type(ReplayToken).runtimeCode);
        vm.deal(address(account), 1 ether);
        token.seed(address(account), 100);
        vm.warp(1794614401);
    }

    function frame(uint256 e)
        internal
        view
        returns (NativeFinality.Frame memory, bytes memory, bytes memory, bytes memory, bytes32)
    {
        return abi.decode(
            load(string.concat("epoch", vm.toString(e))), (NativeFinality.Frame, bytes, bytes, bytes, bytes32)
        );
    }

    function action(uint256 n) internal view returns (ActionProof memory, bytes memory) {
        return abi.decode(load(string.concat("action", vm.toString(n))), (ActionProof, bytes));
    }

    function advance(uint256 e) internal {
        (
            NativeFinality.Frame memory f,
            bytes memory rows,
            bytes memory votes,
            bytes memory proposal,
            bytes32 expected
        ) = frame(e);
        vm.prank(RELAYER);
        uint256 before = gasleft();
        inbox.advance(f, rows, votes, proposal);
        require(before - gasleft() < 14500000, "epoch gas regression");
        require(inbox.tip() == expected && inbox.epoch() == e, "divergent tip");
    }

    function testRealReplayMovesEtherAndToken() external {
        bytes32 old = inbox.roster();
        for (uint256 e = 1; e <= 8; ++e) {
            bytes32 next = inbox.nextRoster();
            advance(e);
            if (e == 4 || e == 8) {
                require(inbox.roster() == next && next != old);
                old = next;
            } else {
                require(inbox.roster() == old);
            }
        }
        require(inbox.tip() == LAST);
        (ActionProof memory p, bytes memory payload) = action(1);
        vm.prank(RELAYER);
        account.execute(p, payload);
        require(TARGET.balance == 0.1 ether && address(account).balance == 0.9 ether);
        vm.expectRevert(EthereumAccount.InvalidOrder.selector);
        account.execute(p, payload);
        (p, payload) = action(2);
        vm.prank(address(0xBEEF));
        account.execute(p, payload);
        require(account.settled() == 2 && token.balanceOf(TARGET) == 73 && token.balanceOf(address(account)) == 27);
    }

    function testUnfinalizedOrAlteredDecisionCannotSpend() external {
        (ActionProof memory p, bytes memory payload) = action(1);
        vm.expectRevert();
        account.execute(p, payload);
        advance(1);
        vm.expectRevert();
        account.execute(p, bytes.concat(payload, hex"00"));
        p.id ^= bytes32(uint256(1));
        vm.expectRevert();
        account.execute(p, payload);
        (p, payload) = action(1);
        p.registry[162] ^= 0x01;
        vm.expectRevert(NativeInbox.BadRegistry.selector);
        account.execute(p, payload);
        (p, payload) = action(1);
        p.controlNonce = 2;
        vm.expectRevert(NativeInbox.BadAuthorization.selector);
        account.execute(p, payload);
        (p, payload) = action(1);
        p.signature[7777] ^= 0x04;
        vm.expectRevert(NativeInbox.BadAuthorization.selector);
        account.execute(p, payload);
        (p, payload) = action(1);
        p.messages[0] = p.decisions[0];
        vm.expectRevert();
        account.execute(p, payload);
        require(account.settled() == 0 && TARGET.balance == 0);
    }

    function testExpiryAndPaymentAreExclusive() external {
        advance(1);
        (ActionProof memory p, bytes memory payload) = action(1);
        vm.warp(p.deadline);
        vm.expectRevert(EthereumAccount.InvalidTime.selector);
        account.expire(p, keccak256(payload));
        account.execute(p, payload);
        vm.warp(p.deadline + 1);
        vm.expectRevert(EthereumAccount.InvalidOrder.selector);
        account.expire(p, keccak256(payload));
        (p, payload) = action(2);
        vm.expectRevert(EthereumAccount.InvalidTime.selector);
        account.execute(p, payload);
        account.expire(p, keccak256(payload));
        vm.expectRevert(EthereumAccount.InvalidOrder.selector);
        account.expire(p, keccak256(payload));
        require(account.settled() == 2 && token.balanceOf(TARGET) == 0);
    }

    function testChangedTargetAndFailureAreRetryable() external {
        advance(1);
        (ActionProof memory p, bytes memory payload) = action(1);
        vm.deal(address(account), 0);
        vm.expectRevert(EthereumAccount.ExecutionFailed.selector);
        account.execute(p, payload);
        require(account.settled() == 0 && !account.used(p.id));
        vm.deal(address(account), 1 ether);
        account.execute(p, payload);
        (p, payload) = action(2);
        vm.etch(address(token), hex"00");
        vm.expectRevert(EthereumAccount.ChangedTarget.selector);
        account.execute(p, payload);
        require(account.settled() == 1 && !account.used(p.id));
        vm.etch(address(token), type(ReplayToken).runtimeCode);
        account.execute(p, payload);
        require(token.balanceOf(TARGET) == 73);
    }

    function testWrongRosterOrBeaconAndRetiredSeat() external {
        (NativeFinality.Frame memory f, bytes memory rows, bytes memory votes, bytes memory proposal,) = frame(1);
        f.opening ^= bytes32(uint256(1));
        vm.expectRevert(NativeFinality.BadBeacon.selector);
        inbox.advance(f, rows, votes, proposal);
        for (uint256 e = 1; e <= 3; ++e) {
            advance(e);
        }
        (f,, votes, proposal,) = frame(4);
        vm.expectRevert();
        inbox.advance(f, rows, votes, proposal);
        require(inbox.epoch() == 3);
        advance(4);
        vm.expectRevert();
        inbox.advance(f, rows, votes, proposal);
    }

    function testNativeQuorumBoundaryAndDuplicateVotes() external {
        for (uint256 e = 1; e <= 7; ++e) {
            advance(e);
        }
        (NativeFinality.Frame memory f, bytes memory rows, bytes memory votes, bytes memory proposal,) = frame(8);
        bytes memory eight = new bytes(7858 * 8);
        bytes memory nine = new bytes(7858 * 9);
        // Seats 1..8 sign for 800. Seat 9 adds 50. The denominator stays 1,200.
        assembly ("memory-safe") {
            mcopy(add(eight, 32), add(votes, 7890), mload(eight))
            mcopy(add(nine, 32), add(votes, 7890), mload(nine))
        }
        vm.expectRevert();
        inbox.advance(f, rows, eight, proposal);
        inbox.stage(f, rows, eight);
        vm.expectRevert();
        inbox.advance(f, rows, eight, proposal);
        require(inbox.epoch() == 7);
        inbox.advance(f, rows, nine, proposal);
        require(inbox.tip() == LAST);
    }

    function testWrongChainRejectsStageAndAdvance() external {
        (NativeFinality.Frame memory f, bytes memory rows, bytes memory votes, bytes memory proposal,) = frame(1);
        vm.chainId(inbox.destination() + 1);
        vm.expectRevert(NativeFinality.WrongChain.selector);
        inbox.stage(f, rows, votes);
        vm.expectRevert(NativeFinality.WrongChain.selector);
        inbox.advance(f, rows, votes, proposal);
    }

    function testRejectsWrongDestinationChainAndWrongProofOrder() external {
        advance(1);
        (ActionProof memory p, bytes memory payload) = action(2);
        vm.expectRevert(EthereumAccount.InvalidOrder.selector);
        account.execute(p, payload);
        (p, payload) = action(1);
        vm.chainId(1);
        vm.expectRevert(NativeFinality.WrongChain.selector);
        account.execute(p, payload);
    }

    function testFuzzChangedLeafIsNeverApproved(uint8 index, uint8 bit) external {
        advance(1);
        (ActionProof memory p, bytes memory payload) = action(1);
        payload[uint256(index) % payload.length] ^= bytes1(uint8(1 << (bit % 8)));
        vm.expectRevert(NativeInbox.BadDecision.selector);
        account.execute(p, payload);
        require(account.settled() == 0 && TARGET.balance == 0);
    }

    function testStagesAreBoundToTheEntireTransition() external {
        (NativeFinality.Frame memory f, bytes memory rows, bytes memory votes, bytes memory proposal, bytes32 tip) =
            frame(1);
        bytes memory one = new bytes(7858);
        assembly ("memory-safe") { mcopy(add(one, 32), add(votes, 32), 7858) }
        inbox.stage(f, rows, one);
        inbox.stage(f, rows, one);
        require(inbox.staged(tip) == 1 && inbox.epoch() == 0);
        vm.expectRevert();
        inbox.advance(f, rows, "", proposal);
        inbox.stage(f, rows, votes);
        f.state[9] ^= bytes32(uint256(1));
        vm.expectRevert();
        inbox.advance(f, rows, "", proposal);
        f.state[9] ^= bytes32(uint256(1));
        proposal[1] ^= 0x80;
        vm.expectRevert(NativeFinality.WrongProposer.selector);
        inbox.advance(f, rows, "", proposal);
        proposal[1] ^= 0x80;
        inbox.advance(f, rows, "", proposal);
        require(inbox.staged(tip) == 0 && inbox.tip() == tip);
    }
}
