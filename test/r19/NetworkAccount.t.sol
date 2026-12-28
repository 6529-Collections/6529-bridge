// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NetworkCounter} from "./NetworkCounter.sol";
import {ICheckpoints} from "../../src/r19/ICheckpoints.sol";
import {Outbox} from "../../src/r19/Outbox.sol";
import {ConsumptionRegister, IOutboxAdmissions} from "../../src/r19/ConsumptionRegister.sol";
import {NetworkAccount} from "../../src/r19/NetworkAccount.sol";

interface NetworkVm {
    struct Log {
        bytes32[] topics;
        bytes data;
        address emitter;
    }
    function readFile(string calldata) external view returns (string memory);
    function parseJsonUint(string calldata, string calldata) external pure returns (uint256);
    function parseJsonBytes32(string calldata, string calldata) external pure returns (bytes32);
    function parseJsonBytes32Array(string calldata, string calldata) external pure returns (bytes32[] memory);
    function parseJsonAddress(string calldata, string calldata) external pure returns (address);
    function parseJsonBytes(string calldata, string calldata) external pure returns (bytes memory);
    function recordLogs() external;
    function getRecordedLogs() external returns (Log[] memory);
    function deal(address, uint256) external;
    function etch(address, bytes calldata) external;
    function warp(uint256) external;
    function roll(uint256) external;
    function prank(address) external;
    function expectRevert(bytes4) external;
    function chainId(uint256) external;
}

contract NetworkAccountTest is ICheckpoints {
    NetworkVm private constant vm = NetworkVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant BLOCK = keccak256("NETWORK fixture");
    address private constant LINE = 0x1919191919191919191919191919191919191919;
    address private constant TARGET = 0x2929292929292929292929292929292929292929;
    address private constant RECEIVER = 0x3939393939393939393939393939393939393939;
    address private constant OPEN = 0x0202020202020202020202020202020202020202;
    address private constant RELAYER = 0x3333333333333333333333333333333333333333;

    NetworkCounter private constant counter = NetworkCounter(TARGET);
    ConsumptionRegister private constant register = ConsumptionRegister(OPEN);
    NetworkAccount private constant account = NetworkAccount(payable(LINE));

    bytes32 private network;
    bytes32 private root;
    uint64 private height;
    uint64 private sourceTime;
    uint64 private finalAt;
    Outbox.Entry[4] private entries;
    Outbox.Proof[4] private proofs;
    NetworkAccount.Call[4] private calls;
    NetworkAccount.Cancellation private cancellation;
    bytes32 private topic;
    bytes[3] private expected;

    function checkpoint(bytes32 blockRoot) external view returns (bytes32, bytes32, uint64, uint64, uint64) {
        require(blockRoot == BLOCK);
        return (network, root, height, sourceTime, finalAt);
    }

    function latest(bytes32 id) external view returns (bytes32) {
        require(id == network);
        return BLOCK;
    }

    function load(string memory json, string memory key, uint64 index) private {
        Outbox.Entry storage e = entries[index];
        e.index = index;
        e.issuerKind = uint8(vm.parseJsonUint(json, string.concat(key, ".issuerKind")));
        e.issuer = vm.parseJsonBytes32(json, string.concat(key, ".issuer"));
        e.policyHash = vm.parseJsonBytes32(json, string.concat(key, ".policyHash"));
        e.line = vm.parseJsonAddress(json, string.concat(key, ".line"));
        e.seq = uint64(vm.parseJsonUint(json, string.concat(key, ".seq")));
        e.kind = uint16(vm.parseJsonUint(json, string.concat(key, ".kind")));
        e.dataHash = vm.parseJsonBytes32(json, string.concat(key, ".dataHash"));
        e.notBefore = uint64(vm.parseJsonUint(json, string.concat(key, ".notBefore")));
        e.noticeSec = uint32(vm.parseJsonUint(json, string.concat(key, ".noticeSec")));
        e.expiresAt = uint64(vm.parseJsonUint(json, string.concat(key, ".expiresAt")));
        e.origin = vm.parseJsonBytes32(json, string.concat(key, ".proposalId"));
        e.register = vm.parseJsonAddress(json, string.concat(key, ".register"));
        bytes32 id = Outbox.entryId(network, 31337, e);
        require(id == vm.parseJsonBytes32(json, string.concat(key, ".entryId")));
        proofs[index] = Outbox.Proof(BLOCK, 4, vm.parseJsonBytes32Array(json, string.concat(key, ".siblings")));
        uint64 previous = uint64(vm.parseJsonUint(json, string.concat(key, ".prevExpiresAt")));
        if (index < 2) {
            calls[index] =
                NetworkAccount.Call(TARGET, TARGET.codehash, 0, 100000, vm.parseJsonBytes(json, ".calldata"), previous);
            if (index == 1) cancellation = NetworkAccount.Cancellation(index, e.seq, id, previous);
        } else if (index == 3) {
            calls[index] = NetworkAccount.Call(RECEIVER, 0, 15, 100000, "", previous);
        }
    }

    function setUp() public {
        string memory json = vm.readFile("fixtures/r19/network/trace.json");
        network = vm.parseJsonBytes32(json, ".network");
        root = vm.parseJsonBytes32(json, ".outboxRoot");
        height = uint64(vm.parseJsonUint(json, ".height"));
        sourceTime = uint64(vm.parseJsonUint(json, ".sourceTime"));
        finalAt = sourceTime + 30;
        vm.warp(finalAt);
        vm.roll(70);
        vm.etch(TARGET, type(NetworkCounter).runtimeCode);
        require(TARGET.codehash == vm.parseJsonBytes32(json, ".counterCodeHash"));
        load(json, ".entries[0]", 0);
        load(json, ".entries[1]", 1);
        load(json, ".entries[2]", 2);
        load(json, ".entries[3]", 3);
        vm.etch(OPEN, address(new ConsumptionRegister(this, network, IOutboxAdmissions(address(0)))).code);
        vm.etch(LINE, address(new NetworkAccount(register, entries[0].policyHash, TARGET)).code);
        vm.deal(LINE, 15);
        topic = vm.parseJsonBytes32(json, ".consumed.logs[0].topic");
        expected[0] = vm.parseJsonBytes(json, ".consumed.logs[0].data");
        expected[1] = vm.parseJsonBytes(json, ".consumed.logs[1].data");
        expected[2] = vm.parseJsonBytes(json, ".consumed.logs[2].data");
    }

    function checkLog(uint256 pos) private {
        NetworkVm.Log[] memory logs = vm.getRecordedLogs();
        require(logs.length == 2);
        require(logs[0].emitter == OPEN && logs[0].topics.length == 1 && logs[0].topics[0] == topic);
        require(keccak256(logs[0].data) == keccak256(expected[pos]));
    }

    function deliver(uint256 i) private {
        account.execute(entries[i], proofs[i], calls[i]);
    }

    function testNetworkCounterVoidAndPayment() external {
        vm.recordLogs();
        vm.prank(RELAYER);
        account.cancel(entries[2], proofs[2], cancellation);
        checkLog(0);
        require(register.consumed(LINE, 2) && !register.consumed(LINE, 1));
        vm.roll(74);
        vm.warp(finalAt + 7 days - 1);
        vm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        deliver(0);
        vm.warp(finalAt + 7 days);
        vm.expectRevert(NetworkAccount.InvalidOrder.selector);
        deliver(3);
        vm.recordLogs();
        vm.prank(RELAYER);
        deliver(0);
        checkLog(1);
        require(counter.count() == 1 && account.next() == 1 && register.consumed(LINE, 0));
        vm.expectRevert(ConsumptionRegister.TooSoon.selector);
        deliver(3);
        vm.roll(78);
        vm.expectRevert(NetworkAccount.InvalidOrder.selector);
        deliver(0);
        vm.expectRevert(NetworkAccount.InvalidOrder.selector);
        deliver(1);
        vm.recordLogs();
        vm.prank(RELAYER);
        deliver(3);
        checkLog(2);
        require(RECEIVER.balance == 15 && LINE.balance == 0);
        require(account.next() == 3 && counter.count() == 1 && register.consumed(LINE, 3));
        vm.roll(82);
        vm.expectRevert(NetworkAccount.InvalidOrder.selector);
        deliver(3);
    }

    function testRetryFromDifferentRelayerAfterFailure() external {
        vm.warp(finalAt + 7 days);
        counter.setPaused(true);
        vm.expectRevert(NetworkAccount.CallFailed.selector);
        deliver(0);
        require(!register.consumed(LINE, 0) && register.nextBlock() == 0);
        require(counter.count() == 0 && account.next() == 0);
        counter.setPaused(false);
        vm.prank(RELAYER);
        deliver(0);
        require(counter.count() == 1 && account.next() == 1);
    }

    function testExactExpiryAndSkip() external {
        vm.warp(entries[0].expiresAt);
        vm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        deliver(0);
        deliver(1);
        require(counter.count() == 1 && account.next() == 2 && !register.consumed(LINE, 0));
        vm.roll(74);
        account.cancel(entries[2], proofs[2], cancellation);
        (bool marked,) = account.marks(1);
        require(!marked && register.consumed(LINE, 2));
    }

    function testIssuerSequenceAndDestination() external {
        vm.warp(finalAt + 7 days);
        vm.expectRevert(NetworkAccount.InvalidOrder.selector);
        deliver(1);
        entries[0].issuerKind = 8;
        vm.expectRevert(NetworkAccount.InvalidAuthority.selector);
        deliver(0);
        entries[0].issuerKind = 3;
        entries[0].issuer = bytes32(uint256(1));
        vm.expectRevert(NetworkAccount.InvalidAuthority.selector);
        deliver(0);
        entries[0].issuer = account.NETWORK();
        entries[0].seq = 1;
        vm.expectRevert(ConsumptionRegister.InvalidProof.selector);
        deliver(0);
        entries[0].seq = 0;
        vm.chainId(1);
        vm.expectRevert(ConsumptionRegister.WrongDestination.selector);
        deliver(0);
    }

    function testPayloadAndRuntime() external {
        vm.warp(finalAt + 7 days);
        calls[0].gasLimit--;
        vm.expectRevert(ConsumptionRegister.InvalidEntry.selector);
        deliver(0);
        calls[0].gasLimit++;
        calls[0].prevExpiresAt = 1;
        vm.expectRevert(ConsumptionRegister.InvalidEntry.selector);
        deliver(0);
        calls[0].prevExpiresAt = 0;
        calls[0].data = hex"12345678";
        vm.expectRevert(NetworkAccount.InvalidCall.selector);
        deliver(0);
        calls[0].data = abi.encodeCall(NetworkCounter.increment, ());
        calls[0].target = RECEIVER;
        vm.expectRevert(NetworkAccount.InvalidCall.selector);
        deliver(0);
        calls[0].target = TARGET;
        vm.etch(TARGET, hex"00");
        vm.expectRevert(NetworkAccount.InvalidCall.selector);
        deliver(0);
        require(!register.consumed(LINE, 0));
    }

    function testPaymentRetryWhenTreasuryShort() external {
        vm.warp(entries[1].expiresAt);
        vm.deal(LINE, 14);
        vm.expectRevert(NetworkAccount.CallFailed.selector);
        deliver(3);
        require(!register.consumed(LINE, 3) && RECEIVER.balance == 0 && LINE.balance == 14);
        vm.deal(LINE, 15);
        vm.prank(RELAYER);
        deliver(3);
        require(register.consumed(LINE, 3) && RECEIVER.balance == 15 && LINE.balance == 0);
    }

    function testNoticeAndPolicy() external {
        vm.warp(finalAt + 7 days);
        entries[0].noticeSec--;
        vm.expectRevert(NetworkAccount.InvalidCall.selector);
        deliver(0);
        entries[0].noticeSec++;
        entries[0].policyHash = 0;
        vm.expectRevert(NetworkAccount.InvalidAuthority.selector);
        deliver(0);
        entries[0].policyHash = account.policy();
        entries[0].kind = 8;
        vm.expectRevert(NetworkAccount.InvalidAuthority.selector);
        deliver(0);
        require(!register.consumed(LINE, 0));
    }

    function testVoidCannotChangeTarget() external {
        cancellation.seq = 0;
        vm.expectRevert(ConsumptionRegister.InvalidEntry.selector);
        account.cancel(entries[2], proofs[2], cancellation);
        require(!register.consumed(LINE, 2));
    }
}
