// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {IStateBridge, FinalizedState} from "./IStateBridge.sol";
import {StateFacts} from "./StateFacts.sol";
import {PackedFacts} from "./PackedFacts.sol";
import {EarlierFacts} from "./EarlierFacts.sol";
import {NativeHistory} from "./NativeHistory.sol";
import {StateFields} from "../../../src/StateV2.sol";
import {StateFactFixture as Data, FixedFactBridge} from "./StateFactFixture.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {WalletTdhReader as Tdh} from "../../../src/r19/WalletTdhReader.sol";

interface FactVm {
    function expectRevert(bytes4) external;
    function readFile(string calldata) external view returns (string memory);
    function readFileBinary(string calldata) external view returns (bytes memory);
    function parseJsonBytes(string calldata, string calldata) external pure returns (bytes memory);
    function parseJsonBytes32(string calldata, string calldata) external pure returns (bytes32);
    function parseJsonUint(string calldata, string calldata) external pure returns (uint256);
    function warp(uint256) external;
}

/// The test double does not authenticate consensus. Its value comes from
/// each fixture, to exercise only the consumer boundary.
abstract contract FactsBase {
    FactVm internal constant vm = FactVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 internal constant PIN = keccak256("offline test anchor");
    bytes32 internal constant ALL = bytes32(type(uint256).max);

    function _reader(FinalizedState memory s) internal returns (StateFacts) {
        return new StateFacts(new FixedFactBridge(s, PIN), PIN);
    }

    event Measured(string claim, uint256 firstGas, uint256 repeatGas, uint256 calldataBytes, uint256 nonzeroBytes);

    /// Pre-encoded requests from separate Foundry tests. Includes bridge reads and
    /// return copy. Does not include transaction intrinsic gas or native verification.
    function _measure(StateFacts reader, string memory label, bytes memory request) internal returns (bytes memory) {
        return _measureCall(address(reader), label, request);
    }

    function _measureCall(address target, string memory label, bytes memory request) internal returns (bytes memory) {
        uint256 beforeGas = gasleft();
        (bool ok, bytes memory result) = target.staticcall(request);
        uint256 firstGas = beforeGas - gasleft();
        require(ok);
        beforeGas = gasleft();
        (bool repeated, bytes memory again) = target.staticcall(request);
        uint256 repeatGas = beforeGas - gasleft();
        require(repeated && keccak256(again) == keccak256(result));
        uint256 nonzero;
        for (uint256 i; i < request.length; ++i) {
            if (request[i] != 0) ++nonzero;
        }
        emit Measured(label, firstGas, repeatGas, request.length, nonzero);
        return result;
    }
}

contract StateFactsGeneratedTest is FactsBase {
    function testEveryKeyUsesOneStateCommitment() public {
        (FinalizedState memory s, bytes[] memory proofs) = Data.sample();
        (bytes[] memory keys, bytes[] memory records) = Data.inputs();
        StateFacts reader = _reader(s);
        bytes[] memory opened = reader.values(s.blockRoot, keys, proofs);
        require(keccak256(abi.encode(opened)) == keccak256(abi.encode(records)));
        (bytes32 decision, bool designated) = reader.mainStage(s.blockRoot, proofs[3]);
        require(designated && decision == Data.DECISION);
        (bool exists, bytes memory proposal) =
            reader.value(s.blockRoot, abi.encodePacked(hex"010b", Data.PROPOSAL), proofs[4]);
        require(exists && proposal.length == 292 && keccak256(proposal) == keccak256(records[4]));
        (bytes32 principal, bool bound) = reader.identity(s.blockRoot, Data.WALLET, [proofs[0], proofs[1]]);
        require(bound && principal == Data.PERSON);
        (int128 rep, uint64 raters, bool present) = reader.rating(s.blockRoot, principal, 1, Data.CATEGORY, proofs[2]);
        require(present && raters == 2 && rep == Data.SCORE);
    }

    function testBalanceAndNumberedUnit() public {
        (FinalizedState memory s, bytes[] memory proofs) = Data.sample();
        StateFacts reader = _reader(s);
        (uint128 amount, bool present) = reader.balance(s.blockRoot, 1, Data.PERSON, Data.ASSET, proofs[6]);
        require(present && amount == 109);
        (address holder, uint8 status, uint16 flags, bool stored) = reader.unit(s.blockRoot, Data.WORK, 1, 5, proofs[7]);
        require(stored && status == 1 && holder == Data.WALLET && flags == 0);
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.unit(s.blockRoot, Data.WORK, 1, 6, proofs[7]);
        vm.expectRevert(StateFacts.WrongQuery.selector);
        reader.balance(s.blockRoot, 5, Data.PERSON, Data.ASSET, proofs[6]);
    }

    function testBurnedUnitRemainsPresentWithoutHolder() public {
        (bytes[] memory keys, bytes[] memory records) = Data.inputs();
        records[7] = abi.encodePacked(hex"17110001", bytes32(0), uint8(3), uint16(0), new bytes(298));
        (FinalizedState memory s, bytes[] memory proofs) = Data.build(keys, records, 19);
        (address holder, uint8 status,, bool stored) = _reader(s).unit(s.blockRoot, Data.WORK, 1, 5, proofs[7]);
        require(stored && holder == address(0) && status == 3);
    }

    function testNativeDecidedVote() public {
        (FinalizedState memory s, bytes[] memory proofs) = Data.sample();
        StateFacts reader = _reader(s);
        (bytes32 outcome, uint64 settled, StateFacts.Winner[] memory winners, bool present) =
            reader.outcome(s.blockRoot, Data.DECISION, Data.AT, proofs[5]);
        require(present && outcome == keccak256("template") && settled == 32);
        require(
            winners.length == 1 && winners[0].entryId == keccak256("entry") && winners[0].rank == 1
                && winners[0].score == -4
        );
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.outcome(s.blockRoot, Data.DECISION, Data.AT + 1, proofs[5]);
    }

    function _refuseResult(uint256 offset, bytes1 variant, bytes4 reason) private {
        (bytes[] memory keys, bytes[] memory records) = Data.inputs();
        records[5][offset] = variant;
        (FinalizedState memory s, bytes[] memory proofs) = Data.build(keys, records, 19);
        StateFacts reader = _reader(s);
        vm.expectRevert(reason);
        reader.outcome(s.blockRoot, Data.DECISION, Data.AT, proofs[5]);
    }

    function testScoringSkippedImportedAndBadRankAreNotNativeDecisions() public {
        _refuseResult(126, 0x01, StateFacts.NoNativeOutcome.selector);
        _refuseResult(8, 0x01, StateFacts.NoNativeOutcome.selector);
        _refuseResult(131, 0x02, StateFacts.NoNativeOutcome.selector);
        _refuseResult(49, 0x02, StateFacts.InvalidRecord.selector);
    }

    function testMainStageCannotBeReadAsRuleSeven() public {
        (bytes[] memory keys, bytes[] memory records) = Data.inputs();
        (FinalizedState memory s, bytes[] memory proofs) = Data.build(keys, records, 7);
        StateFacts reader = _reader(s);
        vm.expectRevert(StateFacts.UnsupportedRule.selector);
        reader.mainStage(s.blockRoot, proofs[3]);
        vm.expectRevert(StateFacts.UnsupportedRule.selector);
        reader.unit(s.blockRoot, Data.WORK, 1, 5, proofs[7]);
    }

    function testUnknownTypedVersionStillAllowsAnExactRawKey() public {
        (bytes[] memory keys, bytes[] memory records) = Data.inputs();
        (FinalizedState memory s, bytes[] memory proofs) = Data.build(keys, records, 20);
        StateFacts reader = _reader(s);
        (bool present, bytes memory record) = reader.value(s.blockRoot, keys[3], proofs[3]);
        require(present && keccak256(record) == keccak256(records[3]));
        vm.expectRevert(StateFacts.UnsupportedRule.selector);
        reader.mainStage(s.blockRoot, proofs[3]);
    }

    function testStoredZeroAndSchemaError() public {
        (bytes[] memory keys, bytes[] memory records) = Data.inputs();
        records[2] = abi.encodePacked(hex"07040001", int128(0), uint64(2));
        (FinalizedState memory s, bytes[] memory proofs) = Data.build(keys, records, 19);
        StateFacts reader = _reader(s);
        (int128 score, uint64 count, bool present) =
            reader.rating(s.blockRoot, Data.PERSON, 1, Data.CATEGORY, proofs[2]);
        require(present && score == 0 && count == 2);
        records[2][3] = 0x02;
        (s, proofs) = Data.build(keys, records, 19);
        reader = _reader(s);
        vm.expectRevert(StateFacts.InvalidRecord.selector);
        reader.rating(s.blockRoot, Data.PERSON, 1, Data.CATEGORY, proofs[2]);
    }

    function testActivePolicyAndBindingIndex() public {
        (bytes[] memory keys, bytes[] memory records) = Data.inputs();
        records[1][5] = 0x02;
        (FinalizedState memory s, bytes[] memory proofs) = Data.build(keys, records, 19);
        StateFacts reader = _reader(s);
        vm.expectRevert(StateFacts.InactiveIdentity.selector);
        reader.identity(s.blockRoot, Data.WALLET, [proofs[0], proofs[1]]);
        records[1][5] = 0x01;
        records[0][73] = 0x01;
        (s, proofs) = Data.build(keys, records, 19);
        reader = _reader(s);
        vm.expectRevert(StateFacts.InvalidRecord.selector);
        reader.identity(s.blockRoot, Data.WALLET, [proofs[0], proofs[1]]);
    }

    function testRefuseEmptyBatchMissingProofAndChangedBridgePin() public {
        (FinalizedState memory s, bytes[] memory proofs) = Data.sample();
        StateFacts reader = _reader(s);
        bytes[] memory none = new bytes[](0);
        vm.expectRevert(StateFacts.WrongQuery.selector);
        reader.values(s.blockRoot, none, none);
        vm.expectRevert(StateFacts.WrongQuery.selector);
        reader.values(s.blockRoot, proofs, none);
        vm.expectRevert(StateProof.InvalidProof.selector);
        reader.value(s.blockRoot, hex"0001", "");
        IStateBridge source = reader.bridge();
        vm.expectRevert(StateFacts.WrongBridge.selector);
        new StateFacts(source, keccak256("another anchor"));
    }

    function testFactNeedsBothRootsAndMatchingMetadata() public {
        (FinalizedState memory s, bytes[] memory proofs) = Data.sample();
        for (uint256 i; i < 10; ++i) {
            FinalizedState memory altered = abi.decode(abi.encode(s), (FinalizedState));
            if (i == 0) altered.stateRoot = keccak256("different state");
            if (i == 1) altered.network = keccak256("other network");
            if (i == 2) altered.rule = 18;
            if (i == 3) ++altered.height;
            if (i == 4) ++altered.nativeTimeMs;
            if (i == 5) altered.scheduleRoot = keccak256("wrong schedule");
            if (i == 6) altered.rosterRoot = keccak256("wrong roster");
            if (i == 7) altered.epoch = 0;
            if (i == 8) --altered.epoch;
            if (i == 9) altered.slot = altered.height - 1;
            StateFacts reader = _reader(altered);
            vm.expectRevert(StateFacts.WrongSnapshot.selector);
            reader.value(s.blockRoot, hex"0f06", proofs[3]);
        }
        StateFacts current = _reader(s);
        vm.expectRevert(StateFacts.WrongSnapshot.selector);
        current.value(keccak256("another block"), hex"0f06", proofs[3]);
    }

    function testSkippedEpochBoundaryAcceptsEarlierBlock() public {
        (FinalizedState memory s, bytes[] memory proofs) = Data.sample();
        ++s.epoch;
        (bytes32 decision, bool present) = _reader(s).mainStage(s.blockRoot, proofs[3]);
        require(present && decision == Data.DECISION);
    }
}

contract StateFactsValidatorTest is FactsBase {
    StateFacts private reader;
    bytes32 private blockRoot;
    bytes32 private constant PERSON = 0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa;
    bytes32 private constant CATEGORY = 0xcccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc;

    function setUp() external {
        string memory j = vm.readFile("fixtures/r19/identity/vectors.json");
        FinalizedState memory s;
        s.network = vm.parseJsonBytes32(j, ".initial.networkId");
        s.blockRoot = vm.parseJsonBytes32(j, ".initial.blockRoot");
        s.stateRoot = vm.parseJsonBytes32(j, ".initial.stateCommitment");
        s.scheduleRoot = vm.parseJsonBytes32(j, ".initial.ruleScheduleRoot");
        s.slot = 181440;
        s.epoch = 22680;
        s.height = 4;
        s.nativeTimeMs = 1800014400000;
        s.rule = 19;
        s.verifierVersion = 1;
        blockRoot = s.blockRoot;
        reader = _reader(s);
    }

    function _proof(string memory selector) private view returns (bytes memory) {
        return
            vm.parseJsonBytes(vm.readFile("fixtures/r19/identity/vectors.json"), string.concat(selector, ".stateProof"));
    }

    function _measureRating(
        string memory name,
        string memory selector,
        uint8 matter,
        bytes32 category,
        int128 expected,
        uint64 count
    ) private {
        bytes memory request = abi.encodeCall(reader.rating, (blockRoot, PERSON, matter, category, _proof(selector)));
        (int128 score, uint64 raters, bool present) =
            abi.decode(_measure(reader, name, request), (int128, uint64, bool));
        require(present && score == expected && raters == count);
    }

    function testMeasureAggregateRep() public {
        _measureRating("R19 total REP", ".initial.repA", 1, ALL, 200, 2);
    }

    function testMeasureCategoryRep() public {
        _measureRating("R19 category REP", ".initial.categoryA", 1, CATEGORY, 125, 1);
    }

    function testMeasureNic() public {
        _measureRating("R19 NIC", ".initial.nicA", 2, bytes32(0), 100, 1);
    }

    function testIdentityProofAndAbsence() public view {
        (bytes32 id, bool bound) =
            reader.identity(blockRoot, Data.WALLET, [_proof(".initial.bindingA"), _proof(".initial.principalA")]);
        require(bound && id == PERSON);
        (id, bound) = reader.identity(
            blockRoot, 0x4444444444444444444444444444444444444444, [_proof(".initial.bindingD"), bytes("")]
        );
        require(!bound && id == 0);
    }

    function testHistoricalEligibilityAgeBelongsToApp() public {
        vm.warp(1_900_000_000);
        (int128 score,, bool present) = reader.rating(blockRoot, PERSON, 2, 0, _proof(".initial.nicA"));
        require(present && score == 100);
    }

    function testNoMixingRootsOrSubjects() public {
        bytes memory nic = _proof(".initial.nicA");
        bytes memory later = _proof(".changed.nicA");
        bytes memory category = _proof(".initial.categoryA");
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.rating(blockRoot, PERSON, 1, ALL, category);
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.rating(blockRoot, Data.PERSON, 2, 0, nic);
        vm.expectRevert(StateProof.WrongBlock.selector);
        reader.rating(blockRoot, PERSON, 2, 0, later);
        vm.expectRevert(StateFacts.WrongQuery.selector);
        reader.rating(blockRoot, PERSON, 1, 0, category);
        vm.expectRevert(StateFacts.WrongQuery.selector);
        reader.rating(blockRoot, PERSON, 2, CATEGORY, nic);
        bytes[] memory keys = new bytes[](2);
        bytes[] memory proofs = new bytes[](2);
        keys[0] = abi.encodePacked(hex"070401", PERSON, uint8(1), CATEGORY);
        keys[1] = abi.encodePacked(hex"070401", PERSON, uint8(2), bytes32(0));
        proofs[0] = category;
        proofs[1] = later;
        vm.expectRevert(StateProof.WrongBlock.selector);
        reader.values(blockRoot, keys, proofs);
    }
}

/// Real state proofs exported from the signed synthetic Rule 7 history.
/// The fixed bridge isolates the costs of the consumer from that of finality.
abstract contract NativeFactsBase is FactsBase {
    bytes32 internal constant ROOT = 0x43a24b25662f90fc07125a0a3a0643610de3f0c4918561766504401e10076092;
    bytes32 internal constant PERSON = 0xad87ebe496a9a9c5d7b32b38868f0ce869ddc381d8182c4af984b19ea00e8204;
    bytes32 internal constant CATEGORY = 0xed34c09054688ddbbd73af85730b954bc123fee11e0687271c0f03d27ba9c951;
    bytes32 internal constant RATER = 0xf3744651484906864a7fac966ae12a306c44e4ab6dd28b3342817e4cb1b92d7a;
    address internal constant WALLET = address(bytes20(hex"b910b5df37cee0756d1bda90c3d4bc5b04f1103a"));

    struct Leaf {
        Tdh.Standing standing;
        uint32 index;
        bytes32[] siblings;
    }

    StateFacts internal reader;

    function setUp() public virtual {
        FinalizedState memory s;
        s.network = 0x1f77537f84df65f61b100127909679ac50a9e97584313fe7f155d0f1c8eb1c6b;
        s.blockRoot = ROOT;
        s.stateRoot = 0x890a042b674d83f305a02f23f61aac8deca37877d55880ea0e677b874e4c4e71;
        s.scheduleRoot = 0xb6b2e4a8409a746f32f8f3edeaa851cc8203dac814ca043e012122936e7806e7;
        s.rosterRoot = 0xbe908f2219ebf2ce813396d20d205240daa267fa52278fca85895e26d3e0cdad;
        s.epoch = 237;
        s.slot = 1896;
        s.height = 1895;
        s.nativeTimeMs = 1793023200000;
        s.rule = 7;
        s.verifierVersion = 1;
        reader = _reader(s);
    }

    function _proofs() internal view returns (bytes[] memory proofs, Tdh.Proofs memory daily) {
        bytes memory encoded = vm.readFileBinary("fixtures/r19/state/proofnic.abi");
        (bytes memory record, address wallet, bytes32 p, bytes32 c, bytes[] memory paths, Leaf memory leaf) =
            abi.decode(encoded, (bytes, address, bytes32, bytes32, bytes[], Leaf));
        require(sha256(record) == 0x67e775c398668b0562e5d7b06b0352ca54233122b77291f61cea262ff3308cce);
        require(wallet == WALLET && p == PERSON && c == CATEGORY && paths.length == 12);
        return (paths, Tdh.Proofs(paths[0], paths[1], leaf.standing, leaf.index, leaf.siblings));
    }

    function _keys() internal pure returns (bytes[] memory keys) {
        keys = new bytes[](12);
        keys[0] = hex"0001";
        keys[1] = abi.encodePacked(hex"0d03", uint32(20752));
        keys[2] = abi.encodePacked(hex"0c12", bytes12(0), WALLET);
        keys[3] = abi.encodePacked(hex"0102", WALLET);
        keys[4] = abi.encodePacked(hex"0101", PERSON);
        keys[5] = abi.encodePacked(hex"010a", PERSON, uint8(0));
        keys[6] = abi.encodePacked(hex"070401", PERSON, uint8(2), bytes32(0));
        keys[7] = abi.encodePacked(hex"070401", PERSON, uint8(1), ALL);
        keys[8] = abi.encodePacked(hex"070401", PERSON, uint8(1), CATEGORY);
        keys[9] = abi.encodePacked(hex"0705", CATEGORY);
        keys[10] = abi.encodePacked(hex"0701", RATER, hex"0201", PERSON, bytes32(0));
        keys[11] = hex"0c1a";
    }
}

contract StateFactsNativeTest is NativeFactsBase {
    function testMeasureTwelveFactsInBothTrees() public {
        (bytes[] memory paths,) = _proofs();
        bytes[] memory keys = _keys();
        bytes memory request = abi.encodeCall(reader.values, (ROOT, keys, paths));
        bytes[] memory records = abi.decode(_measure(reader, "R7 twelve paths", request), (bytes[]));
        require(records.length == 12);
        for (uint256 i; i < 12; ++i) {
            (bool present, bytes memory record) = reader.value(ROOT, keys[i], paths[i]);
            require(present == (i < 7 || i > 9) && keccak256(record) == keccak256(records[i]));
        }
        require(keccak256(records[5]) == keccak256(abi.encodePacked(hex"010a0001", WALLET)));
        require(keccak256(records[6]) == keccak256(abi.encodePacked(hex"07040001", int128(36), uint64(1))));
    }

    function testMeasureRegistrationFact() public {
        (bytes[] memory paths,) = _proofs();
        bytes memory request = abi.encodeCall(reader.value, (ROOT, _keys()[2], paths[2]));
        (bool present, bytes memory auth) = abi.decode(_measure(reader, "R7 ValidatorAuth", request), (bool, bytes));
        require(present && auth.length == 102 && bytes4(auth) == 0x0c120001);
    }

    function testMeasureIdentity() public {
        (bytes[] memory paths,) = _proofs();
        bytes memory request = abi.encodeCall(reader.identity, (ROOT, WALLET, [paths[3], paths[4]]));
        (bytes32 p, bool bound) = abi.decode(_measure(reader, "R7 active person", request), (bytes32, bool));
        require(bound && p == PERSON);
    }

    function testMeasureNic() public {
        (bytes[] memory paths,) = _proofs();
        bytes memory request = abi.encodeCall(reader.rating, (ROOT, PERSON, 2, bytes32(0), paths[6]));
        (int128 nic, uint64 count, bool present) =
            abi.decode(_measure(reader, "R7 NIC", request), (int128, uint64, bool));
        require(present && nic == 36 && count == 1);
    }

    function testMeasureDailyWalletAndConsolidation() public {
        (, Tdh.Proofs memory daily) = _proofs();
        bytes memory request = abi.encodeCall(reader.walletTdh, (ROOT, WALLET, daily));
        (uint32 cycle, bytes32 ruleId, Tdh.Standing memory standing) =
            abi.decode(_measure(reader, "R7 wallet and consolidated TDH", request), (uint32, bytes32, Tdh.Standing));
        require(cycle == 20752 && ruleId != 0);
        require(standing.walletTDH == 24540 && standing.identityTDH == 24540 && standing.walletCount == 1);
    }

    function testGenuineRepAbsenceIsSeparateFromOmissionAndPersonalRating() public {
        (bytes[] memory paths,) = _proofs();
        (int128 total, uint64 count, bool present) = reader.rating(ROOT, PERSON, 1, ALL, paths[7]);
        require(!present && total == 0 && count == 0);
        (total, count, present) = reader.rating(ROOT, PERSON, 1, CATEGORY, paths[8]);
        require(!present && total == 0 && count == 0);
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.rating(ROOT, PERSON, 2, 0, paths[10]);
        vm.expectRevert(StateProof.InvalidProof.selector);
        reader.rating(ROOT, PERSON, 1, ALL, "");
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.rating(ROOT, PERSON, 1, CATEGORY, paths[7]);
    }

    function testWalletAndLeafCannotChange() public {
        (, Tdh.Proofs memory daily) = _proofs();
        vm.expectRevert(StateFacts.NoWalletOpening.selector);
        reader.walletTdh(ROOT, address(1), daily);
        daily.standing.identityTDH += 1;
        vm.expectRevert(StateFacts.NoWalletOpening.selector);
        reader.walletTdh(ROOT, WALLET, daily);
    }
}

contract PackedFactsTest is NativeFactsBase {
    PackedFacts private packed;

    function setUp() public override {
        super.setUp();
        packed = new PackedFacts(reader);
    }

    function testMeasureSameTwelvePacked() public {
        (bytes[] memory paths,) = _proofs();
        bytes[] memory keys = _keys();
        // Keep the measured wrapper cold. Packing is an off-chain operation.
        bytes memory packet = new PackedFacts(reader).pack(keys, paths);
        bytes memory request = abi.encodeCall(packed.values, (ROOT, keys, packet));
        bytes memory opened = _measureCall(address(packed), "R7 twelve packed paths", request);
        require(request.length < abi.encodeCall(reader.values, (ROOT, keys, paths)).length * 55 / 100);
        require(keccak256(opened) == keccak256(abi.encode(reader.values(ROOT, keys, paths))));
    }

    function testTwoPathsSingleTreeAndRegistrationFirst() public view {
        (bytes[] memory paths,) = _proofs();
        bytes[] memory keys = _keys();
        bytes[] memory subset = new bytes[](2);
        bytes[] memory openings = new bytes[](2);
        uint8[6] memory selection = [2, 11, 6, 8, 11, 0];
        for (uint256 i; i < 6; i += 2) {
            for (uint256 j; j < 2; ++j) {
                subset[j] = keys[selection[i + j]];
                openings[j] = paths[selection[i + j]];
            }
            bytes memory packet = packed.pack(subset, openings);
            bytes[] memory got = packed.values(ROOT, subset, packet);
            require(keccak256(abi.encode(got)) == keccak256(abi.encode(reader.values(ROOT, subset, openings))));
        }
    }

    function testCodecAgreesWithSdk() public view {
        (bytes[] memory paths,) = _proofs();
        bytes[] memory keys = _keys();
        bytes memory packet = packed.pack(keys, paths);
        require(
            packet.length == 5277
                && keccak256(packet) == 0x014b65d4da3fd3c703112a3875dc7bd5b0eecb8dfae59c6699584d77d995448f
        );
        require(
            keccak256(abi.encodeCall(packed.values, (ROOT, keys, packet)))
                == 0x44855b352b73dcd07c810e6ba70481030bbd802a4f2ee178f489654f9313b1d0
        );
        require(
            keccak256(abi.encodeCall(reader.values, (ROOT, keys, paths)))
                == 0xc2842bc7608a0f525730140409356cb2c67cb028b526184f5c3fc8ce6512a7dc
        );
    }

    function testRejectFramingAndProofChanges() public {
        (bytes[] memory paths,) = _proofs();
        bytes[] memory keys = _keys();
        bytes memory packet = packed.pack(keys, paths);
        vm.expectRevert(PackedFacts.BadPacket.selector);
        packed.values(ROOT, keys, bytes.concat(packet, hex"00"));
        packet[0] = 0x02;
        vm.expectRevert(PackedFacts.BadPacket.selector);
        packed.values(ROOT, keys, packet);
        packet[0] = 0x01;
        packet[7] ^= 0x01;
        vm.expectRevert(StateProof.WrongBlock.selector);
        packed.values(ROOT, keys, packet);
        packet[7] ^= 0x01;
        packet[packet.length - 1] ^= 0x01;
        vm.expectRevert(StateProof.InvalidProof.selector);
        packed.values(ROOT, keys, packet);
        packet[499] = 0xff;
        vm.expectRevert(PackedFacts.BadPacket.selector);
        packed.values(ROOT, keys, packet);
        vm.expectRevert(PackedFacts.BadPacket.selector);
        packed.pack(keys, new bytes[](0));
    }

    function testCannotElideMixedBlocksOrDifferentKeys() public {
        (bytes[] memory paths,) = _proofs();
        bytes[] memory keys = _keys();
        bytes memory packet = packed.pack(keys, paths);
        paths[4][7] ^= 0x01;
        vm.expectRevert(PackedFacts.BadPacket.selector);
        packed.pack(keys, paths);
        paths[4][7] ^= 0x01;
        paths[4][470] ^= 0x01;
        vm.expectRevert(PackedFacts.BadPacket.selector);
        packed.pack(keys, paths);
        paths[4][470] ^= 0x01;
        keys[6] = keys[7];
        vm.expectRevert(PackedFacts.BadPacket.selector);
        packed.pack(keys, paths);
        vm.expectRevert(StateProof.InvalidProof.selector);
        packed.values(ROOT, keys, packet);
    }
}

/// The finality record names an earlier checkpoint. A TxHistory witness lets
/// the same authenticated end block cover a different observer on its chain.
abstract contract EarlierFactsBase is NativeFactsBase {
    bytes32 internal constant PRIOR = 0xdbf8b35f353369d78abf291bc23be4b3613616e412f10af75fb87d7e75504014;
    bytes32 internal constant OLDER = 0xd147c92229b61c9ce8b2f942d3c993db69bec25d1fc5c0f80d110664ad5dbc0c;

    function _state() internal view returns (StateFields memory state) {
        bytes memory encoded = vm.readFileBinary("fixtures/r19/state/proofnic.abi");
        bytes memory record = abi.decode(encoded, (bytes));
        require(sha256(record) == 0x67e775c398668b0562e5d7b06b0352ca54233122b77291f61cea262ff3308cce);
        bytes memory words = new bytes(576);
        for (uint256 i; i < words.length; ++i) {
            words[i] = record[record.length - 576 + i];
        }
        bytes32 tag;
        (tag, state) = abi.decode(words, (bytes32, StateFields));
        require(tag == keccak256("6529.State.v2"));
    }

    function _direct() internal view returns (EarlierFacts.Evidence memory evidence) {
        (bytes[] memory paths,) = _proofs();
        evidence.observer = ROOT;
        evidence.history = hex"0100";
        evidence.finality = paths[11];
        evidence.proof = vm.readFileBinary("fixtures/r19/state/prior-nic.bin");
        require(sha256(evidence.proof) == 0xa58cc7140c666e43c4252903592ee522e8243438ba597f40fbf2b0d03ccbcd34);
    }

    function _historical() internal view returns (EarlierFacts.Evidence memory evidence) {
        evidence.observer = PRIOR;
        // Validator TxHistory.v2 witness for the successor at h1880 under h1895.
        evidence.history = vm.readFileBinary("fixtures/r19/state/prior-history.bin");
        require(sha256(evidence.history) == 0x61345cab22b9c73011e066936f6d17a2a2179587a40b2a0de7122a88d7d194ad);
        evidence.finality = vm.readFileBinary("fixtures/r19/state/prior-finality.bin");
        evidence.proof = vm.readFileBinary("fixtures/r19/state/prior-older-nic.bin");
        require(sha256(evidence.finality) == 0x8ad767776c83042e37a887a37b7384884f5de8463fcbe953c20c6e7793e4b80e);
        require(sha256(evidence.proof) == 0xf0e7f0acca1c3fb436320c49c30362e353b538d0e77ddada5528eb49e254b95d);
    }
}

contract EarlierFactsTest is EarlierFactsBase {
    EarlierFacts private archive;

    function setUp() public override {
        super.setUp();
        archive = new EarlierFacts(reader.bridge(), PIN);
    }

    function testMeasurePriorFinalizedNic() public {
        bytes memory request = abi.encodeCall(archive.value, (ROOT, _state(), PRIOR, _keys()[6], _direct()));
        EarlierFacts.Fact memory fact =
            abi.decode(_measureCall(address(archive), "R7 earlier NIC", request), (EarlierFacts.Fact));
        require(fact.present && fact.height == 1879 && fact.finalizedEpoch == 235 && fact.rule == 7);
        require(
            fact.nativeTimeMs == 1793018400000
                && keccak256(fact.record) == keccak256(abi.encodePacked(hex"07040001", int128(27), uint64(1)))
        );
    }

    function testMeasurePriorFinalizedNicViaHistory() public {
        bytes memory request = abi.encodeCall(archive.value, (ROOT, _state(), OLDER, _keys()[6], _historical()));
        EarlierFacts.Fact memory fact =
            abi.decode(_measureCall(address(archive), "R7 earlier NIC via history", request), (EarlierFacts.Fact));
        require(fact.present && fact.height == 1863 && fact.finalizedEpoch == 233 && fact.rule == 7);
        require(
            fact.nativeTimeMs == 1793013600000
                && keccak256(fact.record) == keccak256(abi.encodePacked(hex"07040001", int128(31), uint64(1)))
        );
    }

    function testEarlierRequiresFinalizedFieldAndItsOwnProof() public {
        StateFields memory state = _state();
        bytes[] memory keys = _keys();
        EarlierFacts.Evidence memory direct = _direct();
        EarlierFacts.Evidence memory historical = _historical();
        bytes32 justified = 0xaaed7a31117c77fbdeaeef94a07ed0266b46c3a3f5105ea653b871b0d7cb2d7d;
        vm.expectRevert(EarlierFacts.WrongCheckpoint.selector);
        archive.value(ROOT, state, justified, keys[6], direct);
        vm.expectRevert(EarlierFacts.WrongCheckpoint.selector);
        archive.value(ROOT, state, PRIOR, keys[6], historical);
        vm.expectRevert(StateProof.WrongKey.selector);
        archive.value(ROOT, state, PRIOR, keys[8], direct);
        direct.proof = historical.proof;
        vm.expectRevert(StateProof.WrongBlock.selector);
        archive.value(ROOT, state, PRIOR, keys[6], direct);
        direct.proof = "";
        vm.expectRevert(StateProof.InvalidProof.selector);
        archive.value(ROOT, state, PRIOR, keys[6], direct);
    }

    function testEarlierRequiresSameEndStateAndObserver() public {
        StateFields memory state = _state();
        bytes memory key = _keys()[6];
        EarlierFacts.Evidence memory evidence = _historical();
        vm.expectRevert(EarlierFacts.WrongEnd.selector);
        archive.value(PRIOR, state, OLDER, key, evidence);
        state.txHistoryAcc = 0;
        vm.expectRevert(NativeHistory.WrongState.selector);
        archive.value(ROOT, state, OLDER, key, evidence);
        state = _state();
        evidence.history[180] ^= 0x01;
        vm.expectRevert(NativeHistory.WrongHistory.selector);
        archive.value(ROOT, state, OLDER, key, evidence);
        evidence.history = hex"0100";
        vm.expectRevert(NativeHistory.WrongAncestor.selector);
        archive.value(ROOT, state, OLDER, key, evidence);
        evidence.observer = ROOT;
        vm.expectRevert(StateProof.WrongBlock.selector);
        archive.value(ROOT, state, OLDER, key, evidence);
    }
}

/// Detached Validator vectors. Both wallets point to one consolidated
/// figure. The applied figure can differ from the sum of wallet figures.
contract WalletGroupFactsTest is FactsBase {
    bytes32 private constant CID = bytes32(type(uint256).max / 255 * 0xc1);
    address private constant SECOND = 0x2222222222222222222222222222222222222222;
    address private constant LAST = 0x3333333333333333333333333333333333333333;

    function _leaf(address wallet, Tdh.Standing memory info) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.TdhWalletLeaf.v1"), wallet, info));
    }

    function _check(bool secondDay) private {
        string memory json = vm.readFile("fixtures/r19/standing/reference.json");
        string memory row = secondDay ? ".proofs[1]." : ".proofs[0].";
        FinalizedState memory state;
        state.blockRoot = vm.parseJsonBytes32(json, string.concat(row, "blockRoot"));
        state.network = vm.parseJsonBytes32(json, string.concat(row, "networkId"));
        state.stateRoot = secondDay
            ? bytes32(0xb2466f0299fa0bcea642b2f3ba917bfa1cd3593c25eeb5f391557d9e938a7c71)
            : bytes32(0x3e001a7f54b775adaa3625f401cc78f6ff62dc4ba0400a22d65b5388c6d0407b);
        // The detached vectors have no finality evidence. Slot and checkpoint
        // epoch below are test inputs for the fixed adapter only.
        state.epoch = 1;
        state.height = secondDay ? 3 : 1;
        state.slot = state.height;
        state.nativeTimeMs = secondDay ? 185000000 : 100000000;
        state.rule = 19;
        state.verifierVersion = 1;
        StateFacts current = _reader(state);
        Tdh.Proofs memory proof;
        proof.meta = vm.parseJsonBytes(json, string.concat(row, "metaProof"));
        proof.day = vm.parseJsonBytes(json, string.concat(row, "dayProof"));
        uint64 group = secondDay ? 125 : 91;
        Tdh.Standing memory first = Tdh.Standing(CID, group, 60, 2);
        Tdh.Standing memory second = Tdh.Standing(CID, group, 40, 2);
        proof.siblings = new bytes32[](2);
        proof.siblings[0] = _leaf(SECOND, second);
        proof.siblings[1] = _leaf(LAST, Tdh.Standing(bytes32(type(uint256).max / 255 * 0xc2), 12, 12, 1));
        proof.standing = first;
        (uint32 cycle, bytes32 rule, Tdh.Standing memory a) = current.walletTdh(state.blockRoot, Data.WALLET, proof);
        require(cycle == (secondDay ? 2 : 1) && rule == bytes32(type(uint256).max / 255));
        proof.siblings[0] = _leaf(Data.WALLET, first);
        proof.standing = second;
        proof.index = 1;
        (,, Tdh.Standing memory b) = current.walletTdh(state.blockRoot, SECOND, proof);
        require(a.cid == b.cid && a.identityTDH == b.identityTDH && a.identityTDH == group);
        require(a.walletTDH == 60 && b.walletTDH == 40 && a.walletCount == 2 && b.walletCount == 2);
        proof.standing.identityTDH = a.walletTDH + b.walletTDH;
        vm.expectRevert(StateFacts.NoWalletOpening.selector);
        current.walletTdh(state.blockRoot, SECOND, proof);
    }

    function testDifferentWalletAndConsolidatedTotalsAcrossTwoDays() public {
        _check(false);
        _check(true);
    }
}

/// Detached native records in a synthetic Rule 19 tree. No checkpoint or
/// execution evidence accompanies this schema interoperability fixture.
contract StateFactsVoteAndUnitTest is FactsBase {
    bytes32 private constant ROOT = 0x8dc692f6b7b4d1f1cfa0b05c1d586397a3963d31cdd6f8110f98da9685ae1917;
    bytes32 private constant DECISION = 0xb3b92ec0981e0b1d2b4960649e38d0df2f24d21144336c51275a2ec6eb128056;
    bytes32 private constant WORK = 0xc3f51d4e0d0a397d0142ab24dd73c6e8b66f77d22b704effdb503c61c2eeccc2;
    uint64 private constant AT = 1_795_086_400_000;
    StateFacts private reader;

    function setUp() external {
        FinalizedState memory state;
        state.network = bytes32(type(uint256).max / 255 * 7);
        state.blockRoot = ROOT;
        state.stateRoot = 0xed277632bcf1e3d763fc56c839e049d5135932dcd4bde1c91a7e4222b7c57339;
        state.epoch = 16;
        state.slot = 128;
        state.height = 123;
        state.nativeTimeMs = AT + 30_000;
        state.rule = 19;
        state.verifierVersion = 1;
        reader = _reader(state);
    }

    function _proof(string memory path) private view returns (bytes memory) {
        return vm.parseJsonBytes(vm.readFile("fixtures/r19/state/records.json"), path);
    }

    function testValidatorThreeRankedWinners() public {
        bytes memory proof = _proof(".outcome");
        (bytes32 outcome, uint64 settled, StateFacts.Winner[] memory winners, bool present) =
            reader.outcome(ROOT, DECISION, AT, proof);
        require(present && settled == 123 && winners.length == 3);
        require(outcome == 0x93d0ad59156b2db1d149fcf7c7cc8104d8def71931ddbe889e9b3381087a5d09);
        require(winners[0].entryId == 0x0bc8f9651a66844dd5bb24b77c2580e521e481478398e802ffcb5665f666924f);
        require(winners[1].entryId == 0x20d6963292d8044fea27cda790f145f8a8657a5bdec23ec110fbb8ec0dcae536);
        require(winners[2].entryId == 0x08d4da2cca2c9591eeeb5dd02f066d3bb3f870805ea8d2b9a5dd50594a47d7f2);
        require(winners[0].score == 53 && winners[1].score == 46 && winners[2].score == 40);
        for (uint256 i; i < winners.length; ++i) {
            require(winners[i].rank == i + 1);
        }
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.outcome(ROOT, DECISION, AT + 1, proof);
    }

    function testValidatorUnitStatesAndAbsence() public {
        (address holder, uint8 status, uint16 flags, bool present) =
            reader.unit(ROOT, WORK, 3, 1, _proof(".unitProofs[0]"));
        require(present && status == 3 && holder == address(0) && flags == 0);
        bytes memory held = _proof(".unitProofs[1]");
        (holder, status, flags, present) = reader.unit(ROOT, WORK, 3, 2, held);
        require(present && status == 1 && holder == address(type(uint160).max / 255 * 0xa4) && flags == 0);
        (holder, status, flags, present) = reader.unit(ROOT, WORK, 3, 4, _proof(".unitProofs[2]"));
        require(present && status == 2 && holder == address(0) && flags == 1);
        (holder, status, flags, present) = reader.unit(ROOT, WORK, 3, 7, _proof(".unitProofs[3]"));
        require(!present && status == 0 && holder == address(0) && flags == 0);
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.unit(ROOT, WORK, 2, 2, held);
    }
}
