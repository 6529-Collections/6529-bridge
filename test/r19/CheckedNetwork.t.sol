// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PaidNetworkFixture} from "./PaidNetworkFixture.sol";
import {CheckpointReplay} from "./CheckpointReplay.sol";
import {NetworkVm} from "./NetworkAccount.t.sol";
import {NetworkCounter} from "./NetworkCounter.sol";
import {OutboxFixture} from "../OutboxFixture.sol";
import {NetworkAccount} from "../../src/r19/NetworkAccount.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {ConsumptionRegister, IOutboxAdmissions} from "../../src/r19/ConsumptionRegister.sol";
import {Outbox} from "../../src/r19/Outbox.sol";

/// One paid NETWORK proposal in the local signed history. The validator
/// verifies transaction signatures and runs the operations. Here the replay
/// authenticates the resulting state, outbox and transaction commitments.
contract CheckedNetworkTest is PaidNetworkFixture {
    NetworkVm private constant vm = NetworkVm(address(cpVm));
    address private constant LINE = 0x1919191919191919191919191919191919191919;
    address private constant TARGET = 0x2929292929292929292929292929292929292929;
    address private constant OPEN = 0x0202020202020202020202020202020202020202;
    address private constant RELAYER = 0x3333333333333333333333333333333333333333;
    bytes32 private constant POLICY = 0x73a049cb8b806417adb09ba66c62ec4e8a9ae9bbaeec063bdcd124daeaee42c7;
    // EthCallApproveBody, chain-tx/src/network.rs.
    bytes32 private constant CALL_TYPE = 0xb4643c028787d54616755d9addad814b9737a4a2164c3f48bb8e78815d1d7f55;

    NetworkAccount private constant account = NetworkAccount(payable(LINE));
    ConsumptionRegister private constant register = ConsumptionRegister(OPEN);
    NetworkCounter private constant counter = NetworkCounter(TARGET);

    function setUp() public {
        loadPaidHistory();
        // CREATE pins the verifier by deployer and nonce before the schedule
        // exists. The register embeds that address, avoiding a hash cycle.
        require(block.chainid == 31337 && address(replay) == 0x3ADD2A25f91D1a73785A204aC8FB006A0Fc5344B);
        vm.etch(OPEN, address(new ConsumptionRegister(replay, replay.NETWORK(), IOutboxAdmissions(address(0)))).code);
        vm.etch(TARGET, type(NetworkCounter).runtimeCode);
        vm.etch(LINE, address(new NetworkAccount(register, POLICY, TARGET)).code);
        require(address(register.checkpoints()) == address(replay) && register.network() == replay.NETWORK());
        require(address(register.admissions()) == address(0) && account.counterCode() == TARGET.codehash);
    }

    // Rebuild this one-account test trie from the actual register runtime.
    // The synthetic head is attested by the native roster. Ethereum consensus
    // and general account trie verification remain outside this test.
    function checkListingHead(bytes calldata item) external view {
        bytes32 stateRoot = keccak256(
            abi.encodePacked(
                hex"f86aa120",
                keccak256(abi.encodePacked(OPEN)),
                hex"b846f8440180a0",
                keccak256(hex"80"),
                hex"a0",
                OPEN.codehash
            )
        );
        require(uint64(bytes8(item[2:10])) == 32 && bytes32(item[42:74]) == stateRoot);
        require(paidTransaction(437) != 0);
    }

    // EthLine v1, role 6, LIVE and unchanged. Match the actual immutable
    // runtime and check the log's Ethereum block against the listed range.
    function checkRegister(bytes32 root, bytes calldata proof) external view {
        replay.checkpoint(root);
        bytes calldata v = StateProof.verify(root, hex"0e060002", proof);
        require(v.length == 117 && bytes4(v[:4]) == 0x0e060001 && address(bytes20(v[4:24])) == OPEN);
        require(bytes32(v[24:56]) == OPEN.codehash && v[56] == 0x06 && v[59] == 0x02 && v[116] == 0);
        require(uint64(bytes8(v[68:76])) == 32);
        require(block.number >= uint64(bytes8(v[76:84])) && uint64(bytes8(v[84:92])) == 0);
    }

    function paidTransaction(uint64 slot) private view returns (bytes32) {
        CheckpointReplay.Transaction[] memory txs = frameAt(slot).txs;
        require(txs.length == 1 && txs[0].code == 0 && txs[0].feePaid != 0 && txs[0].ruUsed != 0);
        return txs[0].id;
    }

    // ProposalValue2 retains the typed action hash. Its stored CE omits
    // calldata but preserves the callDataHash, which both paths check.
    function expectedProposal(bytes32 top, bytes32 creator) private view returns (bytes memory) {
        bytes32 dataHash = keccak256(abi.encodeCall(NetworkCounter.increment, ()));
        bytes32 action = keccak256(
            abi.encode(
                CALL_TYPE, LINE, LINE, TARGET, TARGET.codehash, 0, 0, 100_000, dataHash, dataHash, 0, 7 days, 1 days, 0
            )
        );
        bytes memory stored = abi.encodePacked(
            LINE,
            LINE,
            TARGET,
            TARGET.codehash,
            uint128(0),
            uint8(0),
            uint64(100_000),
            dataHash,
            uint32(0),
            uint64(0),
            uint32(7 days),
            uint32(1 days),
            uint64(0)
        );
        uint64 created = replay.START() + 440 * replay.SLOT();
        return bytes.concat(
            abi.encodePacked(hex"010b0002", account.NETWORK(), creator, uint32(19), uint16(0x0d03), uint16(1), action),
            abi.encodePacked(uint32(stored.length), stored, uint8(0), POLICY, uint32(20787), top),
            abi.encodePacked(uint64(540_000), uint32(6), created, created + uint64(604_860_000), uint64(0)),
            // EXECUTED, no member bits, one sum, all six seats approved, no marks.
            abi.encodePacked(
                uint8(2), uint16(0), uint32(1), uint128(540_000), uint32(6), uint32(6), uint64(540_000), uint32(0)
            )
        );
    }

    function checkDecision(bytes32 root, bytes32 id, bytes calldata proposal, bytes calldata votes) external view {
        replay.checkpoint(root);
        require(id == keccak256(abi.encode(keccak256("6529.ObjectId.v1"), paidTransaction(440), 0, 0x010b)));
        require(paidTransaction(441) != paidTransaction(442));
        bytes32 top = cpVm.parseJsonBytes32(historyJson, ".rosters[0].top");
        require(
            keccak256(abi.encode(keccak256("6529.ChainRosterRoot.v1"), 20787, 6, top, 540_000, 540_000, 0))
                == replay.FIRST_ROSTER()
        );
        bytes calldata p = StateProof.verify(root, abi.encodePacked(hex"010b", id), proposal);
        require(keccak256(p) == keccak256(expectedProposal(top, rosterAt(0)[3].account)), "executed proposal");
        bytes calldata v = StateProof.verify(root, abi.encodePacked(hex"013d", id), votes);
        require(keccak256(v) == keccak256(hex"013d0001000000013f"), "all six votes");
    }

    // The pending native record names the same entry as the cumulative
    // list. This first CALL has no hook or predecessor and uses line 2.
    function checkPending(bytes32 root, Outbox.Entry calldata e, bytes calldata proof) external view {
        replay.checkpoint(root);
        bytes calldata record = StateProof.verify(root, abi.encodePacked(hex"0f01", e.index), proof);
        bytes32 id = Outbox.entryId(replay.NETWORK(), 31337, e);
        bytes memory expected = bytes.concat(
            abi.encodePacked(hex"0f010001", e.issuerKind, e.issuer, e.policyHash, e.line, e.seq, e.kind, e.dataHash),
            abi.encodePacked(e.notBefore, e.noticeSec, e.expiresAt, e.origin, bytes32(0), id, uint16(2), uint64(0))
        );
        require(keccak256(record) == keccak256(expected), "pending entry");
    }

    function checkLogs(NetworkVm.Log[] memory logs, Outbox.Entry memory e) private view {
        require(logs.length == 2 && logs[0].emitter == OPEN && logs[1].emitter == LINE);
        bytes32 id = Outbox.entryId(replay.NETWORK(), 31337, e);
        require(keccak256(logs[0].data) == keccak256(abi.encode(LINE, e.index, id, RELAYER)));
        OutboxFixture.checkCarriedIn(historyJson, ".consumed", 2, OPEN, logs[0].topics, logs[0].data);
        bytes32[] memory topics = logs[1].topics;
        require(topics.length == 3 && topics[0] == keccak256("Executed(bytes32,bytes32,uint64,address,uint128)"));
        require(topics[1] == e.origin && topics[2] == id);
        require(keccak256(logs[1].data) == keccak256(abi.encode(e.seq, TARGET, 0)));
    }

    function testVotedCallAfterFinalityAndNotice() public {
        string memory json = historyJson;
        Outbox.Entry memory e = OutboxFixture.readEntry(json, ".entries[0]");
        require(e.index == 0 && e.seq == 0 && e.noticeSec == 7 days && e.notBefore == 0);
        NetworkAccount.Call memory call =
            NetworkAccount.Call(TARGET, TARGET.codehash, 0, 100_000, abi.encodeCall(NetworkCounter.increment, ()), 0);
        replayThroughSlot(442);
        bytes32 root = replay.head();
        Outbox.Proof memory proof = Outbox.Proof(root, 1, new bytes32[](0));
        replayThroughSlot(449);
        vm.expectRevert(CheckpointReplay.UnknownCheckpoint.selector);
        account.execute(e, proof, call);

        replayThroughSlot(450);
        require(root == replay.latest(replay.NETWORK()));
        (,, uint64 height, uint64 source, uint64 accepted) = replay.checkpoint(root);
        require(height == 18 && accepted == source + 8 hours + 12 && e.expiresAt == source + 8 days);
        vm.roll(cpVm.parseJsonUint(json, ".consumed.blockNumber"));
        this.checkListingHead(frameAt(436).auxiliary[0]);
        this.checkRegister(root, cpVm.parseJsonBytes(json, ".openRegister"));
        this.checkPending(root, e, cpVm.parseJsonBytes(json, ".outboxEntry"));
        this.checkDecision(
            root, e.origin, cpVm.parseJsonBytes(json, ".proposal"), cpVm.parseJsonBytes(json, ".networkVotes")
        );

        vm.warp(accepted + 7 days - 1);
        vm.expectRevert(ConsumptionRegister.InvalidTime.selector);
        account.execute(e, proof, call);
        require(counter.count() == 0 && !register.consumed(LINE, 0));
        vm.warp(accepted + 7 days);
        vm.recordLogs();
        vm.prank(RELAYER);
        account.execute(e, proof, call);
        checkLogs(vm.getRecordedLogs(), e);
        vm.roll(register.nextBlock());
        vm.expectRevert(NetworkAccount.InvalidOrder.selector);
        account.execute(e, proof, call);
        require(counter.count() == 1 && account.next() == 1 && register.consumed(LINE, 0));
    }
}
