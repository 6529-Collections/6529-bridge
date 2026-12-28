// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {ICheckpoints} from "../../src/r19/ICheckpoints.sol";
import {Outbox} from "../../src/r19/Outbox.sol";
import {ConsumptionRegister, IOutboxAdmissions} from "../../src/r19/ConsumptionRegister.sol";
import {WaveResult} from "../../src/r19/WaveResult.sol";
import {OutboxFixture, OutboxJson} from "../OutboxFixture.sol";

interface WaveVm is OutboxJson {
    function expectRevert(bytes4 selector) external;
    function etch(address target, bytes calldata code) external;
    function prank(address sender) external;
    function warp(uint256 time) external;
}

/// A single fixed root for the validator's direct handler test.
contract WaveResultTest is ICheckpoints {
    WaveVm constant vm = WaveVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 constant BLOCK = keccak256("wave fixture block");
    bytes32 constant NETWORK = 0x0707070707070707070707070707070707070707070707070707070707070707;
    address constant LINE = 0x5858585858585858585858585858585858585858;
    address constant REGISTER = 0x0202020202020202020202020202020202020202;
    bytes32 root;
    bytes32 decision;
    bytes32 outcome;
    uint64 d;
    bytes winners;
    Outbox.Entry entry;
    Outbox.Proof proof;
    WaveResult reader;
    error UnknownBlock();

    function setUp() public {
        string memory json = vm.readFile("fixtures/r19/wave/wave.json");
        require(vm.parseJsonBytes32(json, ".networkId") == NETWORK && vm.parseJsonUint(json, ".ruleVersion") == 19);
        require(vm.parseJsonUint(json, ".destinationChainId") == block.chainid);
        reader = new WaveResult(this, NETWORK, vm.parseJsonBytes32(json, ".waveId"), LINE, REGISTER);
        decision = vm.parseJsonBytes32(json, ".decisionId");
        d = uint64(vm.parseJsonUint(json, ".dMs"));
        outcome = vm.parseJsonBytes32(json, ".outcomeHash");
        winners = vm.parseJsonBytes(json, ".winnersCE");
        root = vm.parseJsonBytes32(json, ".root");
        entry = OutboxFixture.readEntry(json, ".entry");
        proof.blockRoot = BLOCK;
        proof.count = 1;
        vm.warp(entry.notBefore);
    }

    function checkpoint(bytes32 blockRoot) external view returns (bytes32, bytes32, uint64, uint64, uint64) {
        if (blockRoot != BLOCK) revert UnknownBlock();
        return (NETWORK, root, 100, 1_800_000_000, 1_800_000_000);
    }

    function latest(bytes32) external pure returns (bytes32) {
        return BLOCK;
    }

    function testValidatorResultAndCanonicalPayload() public view {
        string memory json = vm.readFile("fixtures/r19/wave/wave.json");
        WaveResult.Observation memory r = reader.read(decision, d, outcome, winners, entry, proof);
        require(r.blockRoot == BLOCK && r.height == vm.parseJsonUint(json, ".height"));
        require(
            r.resultId == vm.parseJsonBytes32(json, ".resultId") && r.outcomeHash == keccak256("local Wave outcome")
        );
        require(r.winners.length == 2 && r.winners[0].rank == 1 && r.winners[1].rank == 2);
        require(r.winners[0].score == 99 && r.winners[1].score == -7);
        bytes32 second = bytes32(type(uint256).max / 255);
        require(r.winners[0].entryId == bytes32(3 * uint256(second)) && r.winners[1].entryId == second);
        bytes32 listHash = keccak256(winners);
        require(listHash == vm.parseJsonBytes32(json, ".winnersHash"));
        bytes memory payload = abi.encode(keccak256("6529.OutboxDecision.v1"), decision, d, outcome, listHash);
        require(keccak256(payload) == keccak256(vm.parseJsonBytes(json, ".payload")));
        require(Outbox.entryId(NETWORK, 31337, entry) == vm.parseJsonBytes32(json, ".entryId"));
    }

    function testReadRepeatsAfterExpiryAndCannotConsume() public {
        vm.etch(REGISTER, address(new ConsumptionRegister(this, NETWORK, IOutboxAdmissions(address(0)))).code);
        ConsumptionRegister register = ConsumptionRegister(REGISTER);
        bytes32 id = reader.read(decision, d, outcome, winners, entry, proof).resultId;
        vm.warp(entry.notBefore + entry.noticeSec);
        vm.expectRevert(ConsumptionRegister.WrongRegister.selector);
        vm.prank(LINE);
        register.consume(entry, proof, entry.dataHash, address(this));
        vm.warp(entry.expiresAt);
        require(reader.read(decision, d, outcome, winners, entry, proof).resultId == id);
        require(!register.consumed(LINE, entry.index) && register.nextBlock() == 0);
    }

    function testWaveLineRegisterPolicyAndKindScope() public {
        Outbox.Entry memory e = entry;
        e.issuer = bytes32(uint256(1));
        rejectScope(e);
        e = entry;
        e.line = address(1);
        rejectScope(e);
        e = entry;
        e.register = address(1);
        rejectScope(e);
        e = entry;
        e.policyHash = 0;
        rejectScope(e);
        e = entry;
        e.kind = 1;
        rejectScope(e);
        e = entry;
        e.issuerKind = 3;
        rejectScope(e);
    }

    function rejectScope(Outbox.Entry memory e) private {
        vm.expectRevert(WaveResult.InvalidScope.selector);
        reader.read(decision, d, outcome, winners, e, proof);
    }

    function testWrongDecisionTimeTemplateScoreOrBlock() public {
        vm.expectRevert(WaveResult.InvalidProof.selector);
        reader.read(bytes32(uint256(3)), d, outcome, winners, entry, proof);
        vm.expectRevert(WaveResult.InvalidProof.selector);
        reader.read(decision, d / 1000, outcome, winners, entry, proof);
        vm.expectRevert(WaveResult.InvalidProof.selector);
        reader.read(decision, d, 0, winners, entry, proof);
        bytes memory changed = winners;
        changed[changed.length - 1] = 0;
        vm.expectRevert(WaveResult.InvalidProof.selector);
        reader.read(decision, d, outcome, changed, entry, proof);
        entry.origin = bytes32(uint256(1));
        vm.expectRevert(WaveResult.InvalidProof.selector);
        reader.read(decision, d, outcome, winners, entry, proof);
        proof.blockRoot = 0;
        vm.expectRevert(UnknownBlock.selector);
        reader.read(decision, d, outcome, winners, entry, proof);
    }

    function testRejectsTrailingBytesWrongRankAndExcessCount() public {
        vm.expectRevert(WaveResult.InvalidWinners.selector);
        reader.read(decision, d, outcome, bytes.concat(winners, hex"00"), entry, proof);
        vm.expectRevert(WaveResult.InvalidWinners.selector);
        reader.read(decision, d, outcome, bytes.concat(hex"00000011", new bytes(17 * 49)), entry, proof);
        bytes memory changed = winners;
        changed[36] = 0x02;
        vm.expectRevert(WaveResult.InvalidWinners.selector);
        reader.read(decision, d, outcome, changed, entry, proof);
    }
}
