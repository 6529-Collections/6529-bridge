// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox as List} from "../../src/Outbox.sol";
import {Outbox} from "../../src/r19/Outbox.sol";
import {ICheckpoints} from "../../src/r19/ICheckpoints.sol";
import {NetworkAccount} from "../../src/r19/NetworkAccount.sol";
import {ConsumptionRegister, IOutboxAdmissions} from "../../src/r19/ConsumptionRegister.sol";

interface DeliveryVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }

    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function prank(address sender) external;
    function deal(address recipient, uint256 amount) external;
    function roll(uint256 height) external;
    function warp(uint256 time) external;
    function chainId(uint256 id) external;
    function getBlockNumber() external view returns (uint256);
    function getBlockTimestamp() external view returns (uint256);
}

// Same code hash throughout. The receiver can revert or return unexpected
// data after a write. Either response must roll back the entire delivery.
contract DeliveryCounter {
    uint256 public calls;
    uint8 private mode;

    function configure(uint8 action) external {
        mode = action;
    }

    function increment() external {
        ++calls;
        if (mode == 10) revert();
        if (mode == 11) {
            assembly ("memory-safe") {
                return(0, 32)
            }
        }
    }
}

/// Fixed synthetic outbox. Two lines share one real open register. CALLs
/// occupy positions 0..7, VOID for CALL i occupies i+8. This exercises
/// destination behavior given a checkpoint, without proving source finality.
contract NetworkModel is ICheckpoints {
    DeliveryVm private constant vm = DeliveryVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant SOURCE = keccak256("lab network");
    bytes32 private constant BLOCK = keccak256("lab block");
    bytes32 private constant OTHER = keccak256("other network block");
    bytes32 private constant POLICY = keccak256("lab policy");
    uint64 private constant READY = 100 + 7 days;
    uint256 private constant FUNDS = 100;

    ConsumptionRegister public register;
    NetworkAccount[2] public lines;
    DeliveryCounter public counter;
    bytes32[32] private tree;
    bool[16] public taken;
    bool[8] private cancelled;
    uint64[2] private cursor;
    uint256[2] private paid;
    uint256 private increments;
    uint256 private nextBlock;

    function initialize() external {
        require(address(register) == address(0));
        vm.roll(70);
        vm.warp(READY - 1);
        register = new ConsumptionRegister(this, SOURCE, IOutboxAdmissions(address(0)));
        counter = new DeliveryCounter();
        for (uint64 i; i < 2; ++i) {
            lines[i] = new NetworkAccount(register, POLICY, address(counter));
            vm.deal(address(lines[i]), FUNDS);
        }
        for (uint64 i; i < 16; ++i) {
            tree[16 + i] = Outbox.entryId(SOURCE, 31337, entry(i));
        }
        for (uint256 i = 15; i != 0; --i) {
            tree[i] = List.node(tree[2 * i], tree[2 * i + 1]);
        }
    }

    function checkpoint(bytes32 root) external view returns (bytes32, bytes32, uint64, uint64, uint64) {
        require(root == BLOCK || root == OTHER);
        bytes32 top = keccak256(abi.encode(keccak256("6529.OutboxRoot.v2"), uint256(16), tree[1]));
        return (root == BLOCK ? SOURCE : OTHER, top, 42, 90, 100);
    }

    function latest(bytes32 network) external pure returns (bytes32) {
        require(network == SOURCE || network == OTHER);
        return network == SOURCE ? BLOCK : OTHER;
    }

    function proof(uint64 i) private view returns (Outbox.Proof memory p) {
        p = Outbox.Proof(BLOCK, 16, new bytes32[](4));
        uint256 node = 16 + i;
        for (uint256 depth; depth < 4; ++depth) {
            p.siblings[depth] = tree[node ^ 1];
            node >>= 1;
        }
    }

    function recipient(uint64 line) private pure returns (address) {
        return address(uint160(0x652900 + line));
    }

    function expiry(uint64 seq) private pure returns (uint64) {
        return READY + 16 * (seq + 1);
    }

    function previous(uint64 seq) private pure returns (uint64) {
        return seq == 0 ? 0 : expiry(seq - 1);
    }

    function instruction(uint64 i) private view returns (NetworkAccount.Call memory c) {
        c.prevExpiresAt = previous(i % 4);
        c.gasLimit = 100_000;
        if (i % 2 == 0) {
            c.target = address(counter);
            c.codeHash = address(counter).codehash;
            c.data = abi.encodeCall(DeliveryCounter.increment, ());
        } else {
            c.target = recipient(i / 4);
            c.value = 10 + i;
        }
    }

    function cancellation(uint64 i) private view returns (NetworkAccount.Cancellation memory) {
        return NetworkAccount.Cancellation(i - 8, i % 4, tree[16 + i - 8], previous(i % 4));
    }

    function entry(uint64 i) private view returns (Outbox.Entry memory e) {
        e.index = i;
        e.issuerKind = 3;
        e.issuer = keccak256(abi.encode(keccak256("6529.SystemAccount.v1"), keccak256("NETWORK")));
        e.policyHash = POLICY;
        e.line = address(lines[i % 8 / 4]);
        e.origin = keccak256(abi.encode("proposal", i));
        e.register = address(register);
        if (i >= 8) {
            e.kind = 2;
            e.expiresAt = READY + 96;
            e.dataHash = keccak256(abi.encode(keccak256("6529.OutboxVoid.v1"), cancellation(i)));
        } else {
            e.kind = 1;
            e.seq = i % 4;
            e.expiresAt = expiry(e.seq);
            e.noticeSec = 7 days;
            e.notBefore = e.seq == 0 ? READY - 2 : READY + e.seq;
            NetworkAccount.Call memory c = instruction(i);
            e.dataHash = keccak256(
                abi.encode(
                    keccak256("6529.OutboxCall.v1"),
                    e.line,
                    c.target,
                    c.codeHash,
                    c.value,
                    uint8(0),
                    c.gasLimit,
                    keccak256(c.data),
                    c.prevExpiresAt
                )
            );
        }
    }

    // The oracle checks every preceding instruction directly, independently
    // of the linked expiry shortcuts used by NetworkAccount.checkOrder.
    function eligible(uint64 i, uint8 action) private view returns (bool) {
        if (action >= 12 || taken[i] || vm.getBlockNumber() < nextBlock) return false;
        uint256 nowSec = vm.getBlockTimestamp();
        if (i >= 8) return nowSec < READY + 96;
        if (cancelled[i] || nowSec < READY + i % 4 || nowSec >= expiry(i % 4)) return false;
        if (i % 2 == 0 && action >= 10) return false;
        for (uint64 j = i - i % 4; j < i; ++j) {
            if (!taken[j] && !cancelled[j] && nowSec < expiry(j % 4)) return false;
        }
        return true;
    }

    function attempt(uint64 i, uint8 action, address relay) private returns (bool, bytes memory) {
        Outbox.Entry memory e = entry(i);
        Outbox.Proof memory p = proof(i);
        address target = e.line;
        bytes memory data;
        if (action == 12) e.register = address(counter);
        if (action == 13) target = address(lines[1 - i % 8 / 4]);
        if (action == 15) p.blockRoot = OTHER;
        if (action == 16) e.policyHash = OTHER;
        if (action == 17) e.issuer = OTHER;
        if (action == 18) vm.chainId(31338);
        if (action == 19) p.siblings[0] = bytes32(0);
        if (action == 21) e.origin = bytes32(0);
        if (action == 14) {
            target = address(register);
            data = abi.encodeCall(ConsumptionRegister.consume, (e, p, e.dataHash, relay));
        } else if (i < 8) {
            NetworkAccount.Call memory c = instruction(i);
            if (action == 20) ++c.gasLimit;
            data = abi.encodeCall(NetworkAccount.execute, (e, p, c));
        } else {
            NetworkAccount.Cancellation memory c = cancellation(i);
            if (action == 20) c.entryId = OTHER;
            data = abi.encodeCall(NetworkAccount.cancel, (e, p, c));
        }
        vm.prank(relay);
        (bool ok, bytes memory result) = target.call(data);
        if (action == 18) vm.chainId(31337);
        return (ok, result);
    }

    function step(uint8 index, uint8 variant, uint8 blocksForward, uint8 secondsForward, bool alternate)
        external
        returns (bytes4)
    {
        uint64 i = index % 16;
        uint8 action = variant % 22;
        vm.roll(vm.getBlockNumber() + blocksForward % 6);
        vm.warp(vm.getBlockTimestamp() + secondsForward % 3);
        counter.configure(action);
        bool expected = eligible(i, action);
        address relay = alternate ? address(0x652911) : address(0x652912);
        if (expected) vm.recordLogs();
        (bool ok, bytes memory result) = attempt(i, action, relay);
        require(ok == expected, "unexpected delivery verdict");
        if (!ok) return bytes4(result);

        uint64 line = i % 8 / 4;
        bool effect = i < 8 || cursor[line] <= i % 4;
        checkReceipts(vm.getRecordedLogs(), i, relay, effect);
        taken[i] = true;
        nextBlock = vm.getBlockNumber() + 4;
        if (i < 8) {
            cursor[line] = 1 + i % 4;
            if (i % 2 == 0) ++increments;
            else paid[line] += 10 + i;
        } else if (effect) {
            cancelled[i - 8] = true;
        }
        return bytes4(0);
    }

    function checkReceipts(DeliveryVm.Log[] memory logs, uint64 i, address relay, bool effect) private view {
        require(logs.length == (effect ? 2 : 1), "unexpected log count");
        Outbox.Entry memory e = entry(i);
        DeliveryVm.Log memory first = logs[0];
        require(first.emitter == address(register) && first.topics.length == 1);
        require(first.topics[0] == keccak256("Consumed(address,uint64,bytes32,address)"));
        require(keccak256(first.data) == keccak256(abi.encode(e.line, i, tree[16 + i], relay)));
        if (!effect) return;
        DeliveryVm.Log memory second = logs[1];
        require(second.emitter == e.line && second.topics.length == 3 && second.topics[1] == e.origin);
        require(second.topics[2] == tree[16 + i % 8]);
        if (i < 8) {
            NetworkAccount.Call memory c = instruction(i);
            require(second.topics[0] == keccak256("Executed(bytes32,bytes32,uint64,address,uint128)"));
            require(keccak256(second.data) == keccak256(abi.encode(e.seq, c.target, c.value)));
        } else {
            require(second.topics[0] == keccak256("Cancelled(bytes32,bytes32,uint64)"));
            require(keccak256(second.data) == keccak256(abi.encode(i % 4)));
        }
    }

    function checkConsumption(uint64 start) external view {
        for (uint64 i = start; i < start + 8; ++i) {
            uint64 line = i % 8 / 4;
            require(register.consumed(address(lines[line]), i) == taken[i]);
            require(!register.consumed(address(lines[1 - line]), i));
        }
    }

    function checkSequence() external view {
        for (uint64 line; line < 2; ++line) {
            require(lines[line].next() == cursor[line]);
            for (uint64 j; j < cursor[line]; ++j) {
                uint64 i = 4 * line + j;
                require(taken[i] || cancelled[i] || vm.getBlockTimestamp() >= expiry(j));
            }
        }
    }

    function checkMarks() external view {
        for (uint64 i; i < 8; ++i) {
            (bool marked, uint64 prev) = lines[i / 4].marks(i % 4);
            require(marked == cancelled[i] && prev == (marked ? previous(i % 4) : 0));
            require(!marked || (taken[8 + i] && !taken[i]));
        }
    }

    function checkPacing() external view {
        require(register.nextBlock() == nextBlock);
    }

    function checkRecipients() external view {
        for (uint64 line; line < 2; ++line) {
            require(recipient(line).balance == paid[line]);
        }
    }

    function checkTreasuries() external view {
        for (uint64 line; line < 2; ++line) {
            require(address(lines[line]).balance + paid[line] == FUNDS);
        }
    }

    function checkIncrements() external view {
        require(counter.calls() == increments);
    }
}

contract NetworkModelTest {
    NetworkModel private model;

    function setUp() external {
        model = new NetworkModel();
        model.initialize();
    }

    struct FuzzSelector {
        address addr;
        bytes4[] selectors;
    }

    function targetContracts() external view returns (address[] memory targets) {
        targets = new address[](1);
        targets[0] = address(model);
    }

    function targetSelectors() external view returns (FuzzSelector[] memory picks) {
        picks = new FuzzSelector[](1);
        bytes4[] memory choices = new bytes4[](1);
        choices[0] = NetworkModel.step.selector;
        picks[0] = FuzzSelector(address(model), choices);
    }

    // Answer Forge's optional discovery calls explicitly. Only step may
    // mutate the model, and the model itself chooses the two relay callers.
    struct FuzzArtifactSelector {
        string artifact;
        bytes4[] selectors;
    }

    struct FuzzInterface {
        address addr;
        string[] artifacts;
    }

    function targetArtifactSelectors() external pure returns (FuzzArtifactSelector[] memory) {
        return new FuzzArtifactSelector[](0);
    }

    function targetArtifacts() external pure returns (string[] memory) {
        return new string[](0);
    }

    function excludeArtifacts() external pure returns (string[] memory) {
        return new string[](0);
    }

    function targetSenders() external pure returns (address[] memory) {
        return new address[](0);
    }

    function excludeSenders() external pure returns (address[] memory) {
        return new address[](0);
    }

    function excludeContracts() external pure returns (address[] memory) {
        return new address[](0);
    }

    function targetInterfaces() external pure returns (FuzzInterface[] memory) {
        return new FuzzInterface[](0);
    }

    function excludeSelectors() external pure returns (FuzzSelector[] memory) {
        return new FuzzSelector[](0);
    }

    function invariant_callConsumption() external view {
        model.checkConsumption(0);
    }

    function invariant_voidConsumption() external view {
        model.checkConsumption(8);
    }

    function invariant_sequenceProgress() external view {
        model.checkSequence();
    }

    function invariant_cancellationLinks() external view {
        model.checkMarks();
    }

    function invariant_globalPacing() external view {
        model.checkPacing();
    }

    function invariant_recipientAmounts() external view {
        model.checkRecipients();
    }

    function invariant_treasuryBalances() external view {
        model.checkTreasuries();
    }

    function invariant_counterEffects() external view {
        model.checkIncrements();
    }

    function testRollbackThenRetryFromDifferentRelay() external {
        require(model.step(0, 0, 0, 0, false) == ConsumptionRegister.InvalidTime.selector);
        require(model.step(0, 10, 0, 1, false) == NetworkAccount.CallFailed.selector);
        require(model.step(0, 11, 0, 0, false) == NetworkAccount.CallFailed.selector);
        require(model.counter().calls() == 0 && model.register().nextBlock() == 0);
        require(!model.register().consumed(address(model.lines(0)), 0) && model.lines(0).next() == 0);
        model.step(0, 0, 0, 0, true);
        require(model.taken(0) && model.counter().calls() == 1);
        require(model.step(4, 0, 3, 0, false) == ConsumptionRegister.TooSoon.selector);
        model.step(4, 0, 1, 0, false);
        require(model.taken(4) && model.counter().calls() == 2);
        require(model.step(0, 0, 4, 0, false) == NetworkAccount.InvalidOrder.selector);
        model.checkIncrements();
        model.checkPacing();
        model.checkConsumption(0);
    }

    function testVoidsBeforeAfterAndBetweenDeliveries() external {
        model.step(9, 0, 0, 0, false);
        require(model.step(9, 0, 4, 0, true) == ConsumptionRegister.AlreadyConsumed.selector);
        require(model.step(2, 0, 0, 2, false) == NetworkAccount.InvalidOrder.selector);
        model.step(0, 0, 0, 1, false);
        model.step(2, 0, 4, 0, true);
        model.step(8, 0, 4, 0, false);
        require(model.step(3, 0, 4, 0, true) == ConsumptionRegister.InvalidTime.selector);
        model.step(3, 0, 0, 1, true);
        require(model.taken(9) && model.taken(8) && !model.taken(1) && model.taken(3));
        require(model.lines(0).next() == 4 && address(model.lines(0)).balance == 87);
        model.checkConsumption(8);
        model.checkMarks();
        model.checkRecipients();
        model.checkTreasuries();
    }

    function testSkipExpiredAndVoidedPredecessors() external {
        model.step(9, 0, 0, 0, false);
        for (uint8 i; i < 8; ++i) {
            model.step(2, 0, 4, 2, true);
        }
        require(!model.taken(2));
        require(model.step(0, 0, 0, 1, false) == ConsumptionRegister.InvalidTime.selector);
        model.step(2, 0, 0, 0, true);
        require(model.taken(2) && !model.taken(0) && model.lines(0).next() == 3);
        model.checkSequence();
        model.checkMarks();
    }

    function testRouteCallerAuthorityAndPayloadForBothKinds() external {
        bytes4[10] memory reasons = [
            ConsumptionRegister.WrongRegister.selector,
            ConsumptionRegister.InvalidEntry.selector,
            ConsumptionRegister.InvalidEntry.selector,
            ConsumptionRegister.InvalidProof.selector,
            NetworkAccount.InvalidAuthority.selector,
            NetworkAccount.InvalidAuthority.selector,
            ConsumptionRegister.WrongDestination.selector,
            ConsumptionRegister.InvalidProof.selector,
            ConsumptionRegister.InvalidEntry.selector,
            NetworkAccount.InvalidAuthority.selector
        ];
        for (uint8 i; i < reasons.length; ++i) {
            require(model.step(0, 12 + i, 0, i == 0 ? 1 : 0, true) == reasons[i]);
            require(model.step(12, 12 + i, 0, 0, false) == reasons[i]);
        }
        model.step(0, 0, 0, 0, true);
        model.step(12, 0, 4, 0, false);
        require(model.taken(0) && model.taken(12));
        require(model.step(4, 0, 4, 0, true) == NetworkAccount.InvalidOrder.selector);
        model.checkConsumption(0);
        model.checkConsumption(8);
    }
}
