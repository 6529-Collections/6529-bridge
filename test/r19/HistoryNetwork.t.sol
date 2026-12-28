// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {HistoryOutbox} from "./HistoryOutbox.sol";
import {CheckpointReplay} from "./CheckpointReplay.sol";
import {NetworkVm} from "./NetworkAccount.t.sol";
import {NetworkCounter} from "./NetworkCounter.sol";
import {NetworkAccount} from "../../src/r19/NetworkAccount.sol";
import {ConsumptionRegister, IOutboxAdmissions} from "../../src/r19/ConsumptionRegister.sol";
import {Outbox} from "../../src/r19/Outbox.sol";

/// The synthetic signed history assumes NETWORK approval at dispatch.
/// Its validator votes establish checkpoint finality under the test pins.
/// The separate paid proposal trace exercises NETWORK voting.
contract HistoryNetworkTest is HistoryOutbox {
    NetworkVm private constant vm = NetworkVm(address(cpVm));
    NetworkAccount private constant account = NetworkAccount(payable(0x1919191919191919191919191919191919191919));
    NetworkCounter private constant counter = NetworkCounter(0x2929292929292929292929292929292929292929);
    ConsumptionRegister private constant register = ConsumptionRegister(0x0202020202020202020202020202020202020202);

    Outbox.Entry private callEntry;
    Outbox.Entry private voidEntry;
    Outbox.Proof private callProof;
    Outbox.Proof private voidProof;
    NetworkAccount.Call private instruction;
    NetworkAccount.Cancellation private cancellation;

    function setUp() public {
        loadOutbox();
        replayTo(2);
        bytes32 root = replay.head();
        bytes32 callId;
        (callEntry, callProof, callId) = opening(2, root);
        (voidEntry, voidProof,) = opening(3, root);
        require(callProof.count == 4 && voidProof.count == 4);
        require(callEntry.noticeSec == 7 days && voidEntry.expiresAt == callEntry.expiresAt);
        vm.etch(address(counter), type(NetworkCounter).runtimeCode);
        vm.etch(
            address(register),
            address(new ConsumptionRegister(replay, replay.NETWORK(), IOutboxAdmissions(address(0)))).code
        );
        vm.etch(address(account), address(new NetworkAccount(register, callEntry.policyHash, address(counter))).code);
        instruction = NetworkAccount.Call(
            address(counter), address(counter).codehash, 0, 100_000, abi.encodeCall(NetworkCounter.increment, ()), 0
        );
        cancellation = NetworkAccount.Cancellation(2, callEntry.seq, callId, 0);
    }

    function finalize() private returns (uint256 start) {
        replayTo(10);
        require(replay.latest(replay.NETWORK()) == callProof.blockRoot);
        (,, uint64 height, uint64 sourceTime, uint64 finalAt) = replay.checkpoint(callProof.blockRoot);
        require(height == 2 && finalAt == sourceTime + 8 hours + 12 seconds);
        start = finalAt + 7 days;
        require(start + 16 hours - 12 seconds == callEntry.expiresAt);
    }

    function testFinalizedVoidPreventsDelayedCall() external {
        replayTo(6);
        (, bytes32 justified) = replay.current();
        require(justified == callProof.blockRoot);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        account.cancel(voidEntry, voidProof, cancellation);
        cpVm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        account.execute(callEntry, callProof, instruction);

        uint256 start = finalize();
        cpVm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        account.execute(callEntry, callProof, instruction);
        account.cancel(voidEntry, voidProof, cancellation);
        (bool marked,) = account.marks(0);
        require(marked && register.consumed(address(account), 3));

        vm.roll(register.nextBlock());
        cpVm.warp(start);
        cpVm.expectRevert(NetworkAccount.InvalidOrder.selector);
        account.execute(callEntry, callProof, instruction);
        require(counter.count() == 0 && !register.consumed(address(account), 2));
    }

    function testSiblingFromWrongPairCannotProveCall() external {
        uint256 start = finalize();
        cpVm.warp(start);
        callProof.siblings[0] = voidProof.siblings[0];
        cpVm.expectRevert(ConsumptionRegister.InvalidProof.selector);
        account.execute(callEntry, callProof, instruction);
        require(!register.consumed(address(account), 2) && counter.count() == 0);
    }

    function testLateFinalityLeavesNoExecutionWindow() external {
        replayTo(9);
        cpVm.warp(callEntry.expiresAt - 7 days);
        replayTo(10);
        (,,,, uint64 finalAt) = replay.checkpoint(callProof.blockRoot);
        require(finalAt + callEntry.noticeSec == callEntry.expiresAt);
        cpVm.warp(callEntry.expiresAt - 1);
        cpVm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        account.execute(callEntry, callProof, instruction);
        cpVm.warp(callEntry.expiresAt);
        cpVm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        account.execute(callEntry, callProof, instruction);
        require(!register.consumed(address(account), 2) && counter.count() == 0);
    }

    /// Inclusion alone does not deliver a VOID. A relayer who waits until
    /// after the CALL succeeds can consume the VOID but cannot undo the call.
    function testCallBeforeVoidDeliveryAtNoticeBoundary() external {
        uint256 start = finalize();
        cpVm.warp(start - 1);
        cpVm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        account.execute(callEntry, callProof, instruction);
        cpVm.warp(start);
        account.execute(callEntry, callProof, instruction);
        require(counter.count() == 1 && register.consumed(address(account), 2));

        vm.roll(register.nextBlock());
        account.cancel(voidEntry, voidProof, cancellation);
        (bool marked,) = account.marks(0);
        require(!marked && register.consumed(address(account), 3));
        require(account.next() == 1 && counter.count() == 1);
    }
}
