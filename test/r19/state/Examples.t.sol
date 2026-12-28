// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateConsumer, FactConsumer, WalletTdhMint, CategoryRepGate, NetworkExhibit} from "./Examples.sol";
import {FinalizedState, IStateBridge} from "./IStateBridge.sol";
import {ReferenceBridge} from "./ReferenceBridge.sol";
import {StateFacts} from "./StateFacts.sol";
import {FixedFactBridge, StateFactFixture} from "./StateFactFixture.sol";
import {StateFactLink} from "./StateFactLink.sol";
import {CompactLink} from "../compact/CompactLink.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeRelay} from "../native/NativeRelay.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {NativeStanding} from "../native/NativeStanding.sol";
import {CheckpointReplay} from "../CheckpointReplay.sol";
import {PaidNetworkFixture} from "../PaidNetworkFixture.sol";
import {StateFields, StateV2} from "../../../src/StateV2.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {WalletTdhReader} from "../../../src/r19/WalletTdhReader.sol";
import {Asset721} from "../../../src/AssetTokens.sol";

interface AppVm {
    function readFile(string calldata path) external view returns (string memory);
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function parseJsonBytes(string calldata json, string calldata key) external pure returns (bytes memory);
    function parseJsonBytes32(string calldata json, string calldata key) external pure returns (bytes32);
    function expectRevert(bytes4 reason) external;
    function expectRevert(bytes calldata reason) external;
    function warp(uint256 timestamp) external;
    function prank(address sender) external;
    function chainId(uint256 chain) external;
}

abstract contract AppLab {
    AppVm internal constant vm = AppVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    // Forge call measurements exclude transaction intrinsic gas. Record the
    // exact ABI size separately, including the method selector.
    event log_named_uint(string label, uint256 value);
}

/// Actual native proposals and votes. Two adjacent finalized roots are
/// available after processing 32 and 40 blocks, respectively.
contract NativeAppTest is AppLab {
    bytes32 private constant PIN = 0xe2d18d5e2b2183edc0231607414afcd6650ec87966c053ddc1eff25157ec4d8e;
    bytes32 private constant FIRST = 0xfddc1c8a2389d6a85ffd29ea14672356eba415114036b97a06fbed870e37d9fc;
    bytes32 private constant SECOND = 0x018c3f9c77323f45e7ecc8b59f88ccded3baeee4ff1eae35e20899e68219351c;
    bytes32 private constant RULE = 0x772d61ed465c80ed3a801927d81183895e4d1f37b069bb9ceaef959a7418ab3f;
    uint64 private constant AT = 1_792_461_600_000;
    uint64 private constant AGE = 4_800_000;
    address private constant OTHER = address(0xcafe);

    struct TdhClaim {
        address wallet;
        bytes[3] paths;
        NativeStanding.Opening opening;
    }

    NativeRelay private source;
    ReferenceBridge private bridge;
    StateFacts private reader;
    WalletTdhMint private mint;
    address private wallet;
    WalletTdhReader.Proofs private proof;
    bytes private evidence;

    function fieldsHash(bytes calldata path) external pure returns (bytes32) {
        return bytes32(path[6:38]);
    }

    function _batch(NativeEvidence.Frame[] memory frames, uint256 first, uint256 count)
        private
        pure
        returns (NativeEvidence.Frame[] memory part)
    {
        part = new NativeEvidence.Frame[](count);
        for (uint256 i; i < count; ++i) {
            part[i] = frames[first + i];
        }
    }

    function _inputs()
        private
        view
        returns (
            NativeRelay.Start memory,
            NativeRoster.Entry[] memory,
            NativeRoster.Entry[] memory,
            NativeEvidence.Frame[] memory,
            TdhClaim[] memory
        )
    {
        return abi.decode(
            vm.readFileBinary("fixtures/r19/native-votes.abi"),
            (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[], TdhClaim[])
        );
    }

    function _proof(TdhClaim memory claim) private pure returns (WalletTdhReader.Proofs memory) {
        return WalletTdhReader.Proofs(
            claim.paths[0], claim.paths[1], claim.opening.standing, claim.opening.index, claim.opening.siblings
        );
    }

    function setUp() public {
        (
            NativeRelay.Start memory start,
            NativeRoster.Entry[] memory roster,,
            NativeEvidence.Frame[] memory frames,
            TdhClaim[] memory claims
        ) = _inputs();
        source = new NativeRelay(PIN, start);
        source.openRoster(20746, roster);
        bridge = new ReferenceBridge(source, PIN);
        reader = new StateFacts(bridge, PIN);
        mint = new WalletTdhMint(bridge, PIN, reader, RULE, 25_663, AGE, 0);
        TdhClaim memory claim = claims[0];
        wallet = claim.wallet;
        proof = _proof(claim);
        for (uint256 i; i < 24; i += 8) {
            source.relay(_batch(frames, i, 8));
        }
        string memory h16 = vm.readFile("fixtures/r19/local-record/h16.json");
        bytes32 hash = this.fieldsHash(vm.parseJsonBytes(h16, ".proofs[0].stateProof"));
        bridge.advance(abi.encode(bytes32(0), _batch(frames, 24, 8), frames[15].state, hash));
        require(bridge.latest().blockRoot == FIRST && source.height() == 32);
        evidence = abi.encode(FIRST, _batch(frames, 32, 8), frames[23].state, this.fieldsHash(claim.paths[0]));
        // The second checkpoint becomes final 16 native slots after its block.
        vm.warp((AT + AGE) / 1000);
    }

    function testAdvanceAndMintThenTransfer() public {
        bytes memory update = evidence;
        WalletTdhReader.Proofs memory paths = proof;
        vm.prank(wallet);
        uint256 before = gasleft();
        uint256 id = mint.mint(update, SECOND, paths);
        emit log_named_uint("Atomic advance and mint gas", before - gasleft());
        emit log_named_uint("Atomic calldata bytes", abi.encodeCall(mint.mint, (update, SECOND, paths)).length);
        require(bridge.latest().blockRoot == SECOND && source.height() == 40);
        require(mint.minted(wallet) && mint.token().ownerOf(id) == wallet && mint.token().balanceOf(wallet) == 1);
        // A different application can use the new shared state immediately.
        (uint32 day, bytes32 rule, WalletTdhReader.Standing memory s) = reader.walletTdh(SECOND, wallet, paths);
        require(day == 20746 && rule == RULE && s.walletTDH == 25_663);
        address nft = address(mint.token());
        vm.prank(wallet);
        Asset721(nft).transferFrom(wallet, OTHER, id);
        require(mint.token().ownerOf(id) == OTHER);
        vm.expectRevert(WalletTdhMint.AlreadyMinted.selector);
        vm.prank(wallet);
        mint.mint("", SECOND, paths);
    }

    function testPublishPreprocessedResultAndMint() public {
        // Another sender has already supplied the signed blocks and votes.
        (bytes32 previous, NativeEvidence.Frame[] memory frames, StateFields memory fields, bytes32 hash) =
            abi.decode(evidence, (bytes32, NativeEvidence.Frame[], StateFields, bytes32));
        vm.prank(OTHER);
        source.relay(frames);
        require(bridge.latest().blockRoot == FIRST && source.height() == 40);

        bytes memory publish = abi.encode(previous, new NativeEvidence.Frame[](0), fields, hash);
        WalletTdhReader.Proofs memory paths = proof;
        vm.prank(wallet);
        uint256 before = gasleft();
        uint256 id = mint.mint(publish, SECOND, paths);
        emit log_named_uint("Publish preprocessed state and mint gas", before - gasleft());
        emit log_named_uint(
            "Publish and mint calldata bytes", abi.encodeCall(mint.mint, (publish, SECOND, paths)).length
        );
        require(bridge.latest().blockRoot == SECOND && mint.token().ownerOf(id) == wallet);
    }

    function testRejectedAtomicMintPreservesOldCommitment() public {
        vm.expectRevert(StateFacts.NoWalletOpening.selector);
        vm.prank(OTHER);
        mint.mint(evidence, SECOND, proof);
        require(bridge.latest().blockRoot == FIRST && source.height() == 32 && !mint.minted(OTHER));
        WalletTdhMint higher = new WalletTdhMint(bridge, PIN, reader, RULE, 25_664, AGE, 0);
        vm.expectRevert(WalletTdhMint.BelowMinimum.selector);
        vm.prank(wallet);
        higher.mint(evidence, SECOND, proof);
        require(source.height() == 32 && bridge.latest().blockRoot == FIRST);
        vm.expectRevert(FactConsumer.WrongCheckpoint.selector);
        vm.prank(wallet);
        mint.mint("", SECOND, proof);
    }

    function testApplicationAloneImposesTheFreshnessAndTdhRule() public {
        bridge.advance(evidence);
        WalletTdhMint another = new WalletTdhMint(bridge, PIN, reader, bytes32(uint256(1)), 1, AGE, 0);
        vm.expectRevert(WalletTdhMint.WrongDay.selector);
        vm.prank(wallet);
        another.mint("", SECOND, proof);
        vm.warp((AT + AGE) / 1000 + 1);
        vm.expectRevert(FactConsumer.StaleCheckpoint.selector);
        vm.prank(wallet);
        mint.mint("", SECOND, proof);
        // The stale root is still authenticated and readable.
        (,, WalletTdhReader.Standing memory s) = reader.walletTdh(SECOND, wallet, proof);
        require(s.walletTDH == 25_663);
        WalletTdhMint relaxed = new WalletTdhMint(bridge, PIN, reader, RULE, 25_663, AGE + 1000, 0);
        vm.prank(wallet);
        uint256 id = relaxed.mint("", SECOND, proof);
        require(relaxed.token().ownerOf(id) == wallet);
        vm.warp(AT / 1000 - 1);
        vm.expectRevert(FactConsumer.WrongCheckpoint.selector);
        vm.prank(wallet);
        mint.mint("", SECOND, proof);
    }

    function _publishDaily(NativeEvidence.Frame[] memory frames, uint256 height, TdhClaim memory claim)
        private
        returns (FinalizedState memory s)
    {
        uint256 end = height + 16;
        for (uint256 i = source.height(); i < end; i += 8) {
            source.relay(_batch(frames, i, end - i > 8 ? 8 : end - i));
        }
        bytes memory publish = abi.encode(
            bridge.latest().blockRoot,
            new NativeEvidence.Frame[](0),
            frames[height - 1].state,
            this.fieldsHash(claim.paths[0])
        );
        s = bridge.advance(publish);
        require(s.height == height && claim.wallet == wallet && s.nativeTimeMs / 86_400_000 == 20747);
        vm.warp((s.nativeTimeMs + AGE) / 1000);
    }

    function testRecentBlockCanStillContainYesterdaysTdh() public {
        (,, NativeRoster.Entry[] memory next, NativeEvidence.Frame[] memory frames, TdhClaim[] memory claims) =
            _inputs();
        for (uint256 i = source.height(); i < 280; i += 8) {
            source.relay(_batch(frames, i, 8));
        }
        source.openRoster(20747, next);
        FinalizedState memory midnight = _publishDaily(frames, 287, claims[2]);
        WalletTdhReader.Proofs memory old = _proof(claims[2]);
        (uint32 day,, WalletTdhReader.Standing memory standing) = reader.walletTdh(midnight.blockRoot, wallet, old);
        require(midnight.slot == 288 && day == 20746 && standing.walletTDH == 25_663);
        vm.expectRevert(WalletTdhMint.WrongDay.selector);
        vm.prank(wallet);
        mint.mint("", midnight.blockRoot, old);
        WalletTdhMint flexible = new WalletTdhMint(bridge, PIN, reader, RULE, 25_663, AGE, 1);
        vm.prank(wallet);
        flexible.mint("", midnight.blockRoot, old);
        require(flexible.minted(wallet) && !mint.minted(wallet));

        // Exactly the same age, but now the applied cycle has caught up.
        FinalizedState memory current = _publishDaily(frames, 311, claims[3]);
        WalletTdhReader.Proofs memory fresh = _proof(claims[3]);
        (day,, standing) = reader.walletTdh(current.blockRoot, wallet, fresh);
        require(current.slot == 312 && day == 20747 && standing.walletTDH == 26_444);
        vm.expectRevert(StateProof.WrongBlock.selector);
        vm.prank(wallet);
        mint.mint("", current.blockRoot, old);
        vm.prank(wallet);
        mint.mint("", current.blockRoot, fresh);
        require(mint.minted(wallet));
    }
}

/// A read-only view of one checkpoint in the separate signed Rule 19 history.
/// The replay checks native finality. A supplied preimage only opens when
/// its hash matches the latest finalized observation in that replay.
contract CheckedAppView is IStateBridge {
    error NotCurrent();
    CheckpointReplay private immutable source;
    bytes32 public immutable bootstrap;
    StateFields private fields;

    constructor(CheckpointReplay replay, bytes memory state) {
        require(block.chainid == 31337);
        source = replay;
        (uint64 epoch, bytes32 root) = replay.current();
        (uint64 oldEpoch, bytes32 oldRoot) = replay.previous();
        require(replay.head() == replay.ANCHOR() && epoch == oldEpoch && root == oldRoot);
        bootstrap = keccak256(
            abi.encode(
                replay.NETWORK(),
                replay.ANCHOR(),
                replay.SCHEDULE(),
                replay.FIRST_ROSTER(),
                replay.initialMix(),
                replay.firstSlot(),
                replay.lastSlot(),
                replay.height(),
                epoch,
                root
            )
        );
        (bytes32 tag, StateFields memory s) = abi.decode(state, (bytes32, StateFields));
        require(tag == keccak256("6529.State.v2") && s.ruleVersion == 19);
        fields = s;
    }

    function latest() external view returns (FinalizedState memory s) {
        s.network = source.NETWORK();
        s.blockRoot = source.latest(s.network);
        CheckpointReplay.Observation memory observed = source.details(s.blockRoot);
        if (observed.commitment != StateV2.hash(fields)) revert NotCurrent();
        s.stateRoot = observed.commitment;
        (s.epoch,) = source.finalized();
        s.slot = (observed.nativeTime - source.START()) / source.SLOT();
        s.height = observed.height;
        s.nativeTimeMs = observed.nativeTime;
        s.rule = observed.version;
        s.scheduleRoot = fields.ruleScheduleRoot;
        s.rosterRoot = fields.rosterRoot;
        s.verifierVersion = 1;
    }

    function advance(bytes calldata) external pure returns (FinalizedState memory) {
        revert("use the signed fixture replay");
    }
}

contract NetworkExhibitTest is PaidNetworkFixture, AppLab {
    bytes32 private constant PROPOSAL = 0x64f13158934aaf376b7d5937b7e2a663914909e9b96107d55f56aecd92e7e4f9;
    bytes32 private constant ACTION = 0x4f157f10ad3d1a7cc9a1377df02a73f86a9d5fade3a87a5f9e93442fdda514b7;
    bytes32 private constant ROOT = 0xed7f6cb00b844dbd3aed343954f20c1566461e8712354eecc39e1dcb209423e9;
    bytes32 private constant PIN = keccak256(
        abi.encode(
            bytes32(type(uint256).max / 255 * 7),
            bytes32(0xd7f2939e04a075e051c17910282477b6536308677ba09c825c9a48bd4388dd6d),
            bytes32(0x0cf20d7e3a6be85fa40b08560c71a8f39b8105225753ef6db42d98c95cf52189),
            bytes32(0x7036b5b55ce77fc0a76f2b9c3813e7786a18b8943a165b8e74c75ad71e541844),
            bytes32(0xf73ad564fabd08771072b5cadee24ef71fe8f2f47967fcbea6699ced5aa9a438),
            uint64(432),
            uint64(482),
            uint64(7),
            uint64(1),
            bytes32(0xa9e7eeadd5e56de2a3547ef3b0fcd87131d73c0d97fea06b8493ba21ee82833e)
        )
    );

    function testExhibitWaitsForFinalizedDispatchThenOpensOnce() public {
        loadPaidHistory();
        CheckedAppView source = new CheckedAppView(replay, frameAt(442).state);
        StateFacts reader = new StateFacts(source, PIN);
        NetworkExhibit exhibit = new NetworkExhibit(source, PIN, reader, PROPOSAL, ACTION);
        bytes memory proposal = cpVm.parseJsonBytes(historyJson, ".proposal");
        replayThroughSlot(449);
        vm.expectRevert(CheckedAppView.NotCurrent.selector);
        exhibit.open(ROOT, proposal);
        replayThroughSlot(450);
        require(source.latest().blockRoot == ROOT && source.latest().height == 18);
        NetworkExhibit wrong = new NetworkExhibit(source, PIN, reader, PROPOSAL, bytes32(uint256(2)));
        vm.expectRevert(NetworkExhibit.WrongDecision.selector);
        wrong.open(ROOT, proposal);
        NetworkExhibit unrelated = new NetworkExhibit(source, PIN, reader, bytes32(uint256(1)), ACTION);
        vm.expectRevert(StateProof.WrongKey.selector);
        unrelated.open(ROOT, proposal);
        // Only dispatch matters to this exhibit. An Ethereum transaction is
        // neither required nor executed when it opens.
        vm.warp(block.timestamp + 365 days);
        vm.prank(address(0xbad9e));
        uint256 before = gasleft();
        exhibit.open(ROOT, proposal);
        emit log_named_uint("Open exhibit gas", before - gasleft());
        emit log_named_uint("Exhibit calldata bytes", abi.encodeCall(exhibit.open, (ROOT, proposal)).length);
        require(exhibit.openedAt() == ROOT);
        vm.expectRevert(NetworkExhibit.AlreadyOpen.selector);
        exhibit.open(ROOT, proposal);
    }

    function proposalValue(bytes calldata proof) external pure returns (bytes memory) {
        return StateProof.verify(ROOT, abi.encodePacked(hex"010b", PROPOSAL), proof);
    }

    /// Deliberately synthetic states isolate the application requirement
    /// for EXECUTED, the NETWORK account and the known Rule 19 schema.
    function _decline(bytes memory record, uint32 rule) private {
        bytes[] memory keys = new bytes[](1);
        keys[0] = abi.encodePacked(hex"010b", PROPOSAL);
        bytes[] memory records = new bytes[](1);
        records[0] = record;
        (FinalizedState memory s, bytes[] memory proofs) = StateFactFixture.build(keys, records, rule);
        bytes32 pin = keccak256("isolated policy test");
        FixedFactBridge source = new FixedFactBridge(s, pin);
        StateFacts reader = new StateFacts(source, pin);
        NetworkExhibit exhibit = new NetworkExhibit(source, pin, reader, PROPOSAL, ACTION);
        vm.warp(s.nativeTimeMs / 1000);
        (bool present, bytes memory actual) = reader.value(s.blockRoot, keys[0], proofs[0]);
        require(present && keccak256(actual) == keccak256(record));
        vm.expectRevert(NetworkExhibit.WrongDecision.selector);
        exhibit.open(s.blockRoot, proofs[0]);
        require(exhibit.openedAt() == 0);
    }

    function testPresentDecisionMustMatchExecutionPolicy() public {
        string memory data = vm.readFile("fixtures/r19/checked-network/history.json");
        bytes memory record = this.proposalValue(vm.parseJsonBytes(data, ".proposal"));
        require(record.length == 437 && record[394] == 0x02);
        _decline(record, 18);
        record[394] = 0x01;
        _decline(record, 19);
        record[394] = 0x02;
        record[4] ^= 0x01;
        _decline(record, 19);
    }
}

/// The Validator exported these application vectors at assumed roots.
/// The test double supplies no finality. These tests isolate gate policy.
contract CategoryRepExampleTest is AppLab {
    bytes32 private constant PIN = keccak256("validator identity fixture");
    bytes32 private constant ROOT = 0x48b271cf37f03f26f64aa2a0cafbd150523f0e33ae4466d7e7e1d36a48f2cc15;
    bytes32 private constant CATEGORY = bytes32(type(uint256).max / 255 * 0xcc);
    bytes32 private constant PERSON = bytes32(type(uint256).max / 255 * 0xaa);
    address private constant A = 0x1111111111111111111111111111111111111111;
    address private constant B = 0x2222222222222222222222222222222222222222;
    address private constant C = 0x3333333333333333333333333333333333333333;
    address private constant D = 0x4444444444444444444444444444444444444444;
    uint64 private constant AT = 1_800_014_400_000;
    uint64 private constant AGE = 900_000;
    FixedFactBridge private source;
    StateFacts private reader;
    CategoryRepGate private gate;

    function _path(string memory name) private view returns (bytes memory) {
        string memory data = vm.readFile("fixtures/r19/identity/vectors.json");
        return vm.parseJsonBytes(data, string.concat(".initial.", name, ".stateProof"));
    }

    function setUp() public {
        string memory data = vm.readFile("fixtures/r19/identity/vectors.json");
        FinalizedState memory s;
        s.network = vm.parseJsonBytes32(data, ".initial.networkId");
        s.blockRoot = ROOT;
        s.stateRoot = vm.parseJsonBytes32(data, ".initial.stateCommitment");
        s.nativeTimeMs = AT;
        s.height = 4;
        s.slot = 181440;
        s.epoch = 22680;
        s.scheduleRoot = vm.parseJsonBytes32(data, ".initial.ruleScheduleRoot");
        s.rule = 19;
        s.verifierVersion = 1;
        source = new FixedFactBridge(s, PIN);
        reader = new StateFacts(source, PIN);
        gate = new CategoryRepGate(source, PIN, reader, CATEGORY, 125, AGE);
        vm.warp((AT + AGE) / 1000);
    }

    function testOneEntryAcrossTwoWallets() public {
        bytes[2] memory identity = [_path("bindingA"), _path("principalA")];
        bytes memory category = _path("categoryA");
        vm.prank(A);
        uint256 before = gasleft();
        bytes32 subject = gate.enter(ROOT, identity, category);
        emit log_named_uint("Category admission gas", before - gasleft());
        emit log_named_uint("Category calldata bytes", abi.encodeCall(gate.enter, (ROOT, identity, category)).length);
        require(subject == PERSON && gate.enteredBy(subject) == A);
        identity[0] = _path("bindingB");
        vm.expectRevert(CategoryRepGate.AlreadyEntered.selector);
        vm.prank(B);
        gate.enter(ROOT, identity, category);
    }

    function testCategoryScopeWalletTimeAndPresence() public {
        bytes[2] memory identity = [_path("bindingA"), _path("principalA")];
        bytes memory category = _path("categoryA");
        bytes memory aggregate = _path("repA");
        vm.expectRevert(StateProof.WrongKey.selector);
        vm.prank(A);
        gate.enter(ROOT, identity, aggregate);
        vm.expectRevert(StateProof.WrongKey.selector);
        vm.prank(B);
        gate.enter(ROOT, identity, category);
        vm.expectRevert(StateProof.InvalidProof.selector);
        vm.prank(A);
        gate.enter(ROOT, identity, "");
        CategoryRepGate strict = new CategoryRepGate(source, PIN, reader, CATEGORY, 126, AGE);
        vm.expectRevert(CategoryRepGate.Ineligible.selector);
        vm.prank(A);
        strict.enter(ROOT, identity, category);
        vm.warp((AT + AGE) / 1000 + 1);
        vm.expectRevert(FactConsumer.StaleCheckpoint.selector);
        vm.prank(A);
        gate.enter(ROOT, identity, category);
        require(gate.enteredBy(PERSON) == address(0));
    }

    function testAbsentOrUnboundCannotUseZeroThreshold() public {
        CategoryRepGate zero = new CategoryRepGate(source, PIN, reader, CATEGORY, 0, AGE);
        bytes[2] memory identity = [_path("bindingC"), _path("principalB")];
        bytes memory absent = _path("categoryB");
        vm.expectRevert(CategoryRepGate.Ineligible.selector);
        vm.prank(C);
        zero.enter(ROOT, identity, absent);
        identity[0] = _path("bindingD");
        identity[1] = "";
        vm.expectRevert(CategoryRepGate.Ineligible.selector);
        vm.prank(D);
        zero.enter(ROOT, identity, "");
    }

    function testConfigurationPinsSourceAndExcludesAggregate() public {
        vm.expectRevert(StateConsumer.WrongSource.selector);
        new CategoryRepGate(source, bytes32(uint256(1)), reader, CATEGORY, 125, AGE);
        FixedFactBridge another = new FixedFactBridge(source.latest(), PIN);
        vm.expectRevert(StateConsumer.WrongSource.selector);
        new CategoryRepGate(another, PIN, reader, CATEGORY, 125, AGE);
        vm.expectRevert(StateConsumer.InvalidPolicy.selector);
        new CategoryRepGate(source, PIN, reader, bytes32(type(uint256).max), 1, AGE);
        vm.expectRevert(StateConsumer.InvalidPolicy.selector);
        new CategoryRepGate(source, PIN, reader, 0, 1, AGE);
        vm.chainId(11155111);
        vm.expectRevert(StateConsumer.WrongSource.selector);
        new CategoryRepGate(source, PIN, reader, CATEGORY, 125, AGE);
    }
}

/// Separate light-client experiment from a pinned prior checkpoint.
/// An atomic update and mint makes the same state available to a second
/// app. CompactLink verifies a signed suffix, not the full intervening history.
contract SharedRootExampleTest is AppLab {
    bytes32 private constant CATEGORY = keccak256(abi.encode(keccak256("6529.RepCategory.v1"), keccak256("art")));
    bytes32 private constant RULE = 0xe8b260b3ed1fd294ecc40c35eca110a58aea19a60df896a7a0851c6b95805de5;
    uint64 private constant AGE = 7_200_000;
    uint64 private constant ART_TIME = 1_793_011_200_000;
    bytes32 private constant ART_ROOT = 0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0;

    struct Data {
        bytes record;
        address wallet;
        bytes32 person;
        bytes32 category;
        bytes[] paths;
        NativeStanding.Opening leaf;
    }

    function snapshot(bytes calldata record) external pure returns (FinalizedState memory s) {
        (bytes32 tag, StateFields memory f) = abi.decode(record[record.length - 576:], (bytes32, StateFields));
        require(tag == keccak256("6529.State.v2"));
        s.network = f.networkId;
        s.blockRoot = bytes32(record[16:48]);
        s.stateRoot = StateV2.hash(f);
        s.epoch = uint64(bytes8(record[:8]));
        s.slot = uint64(bytes8(record[88:96]));
        s.height = f.height;
        s.nativeTimeMs = f.nativeTime;
        s.rule = f.ruleVersion;
        s.scheduleRoot = f.ruleScheduleRoot;
        s.rosterRoot = f.rosterRoot;
        s.verifierVersion = 1;
    }

    function _read(string memory path) private view returns (Data memory) {
        // The fixture encodes the six fields as a flat ABI tuple.
        return abi.decode(abi.encodePacked(uint256(32), vm.readFileBinary(path)), (Data));
    }

    function _daily(Data memory d) private pure returns (WalletTdhReader.Proofs memory) {
        return WalletTdhReader.Proofs(d.paths[0], d.paths[1], d.leaf.standing, d.leaf.index, d.leaf.siblings);
    }

    function _shared(StateFacts reader, bytes memory evidence, Data memory d, uint64 tdh, bool rated) private {
        FinalizedState memory wanted = this.snapshot(d.record);
        require(wanted.rule == 7 && d.category == CATEGORY && d.paths.length == 12);
        // The fixture's final signed boundary is 24 five-minute slots after
        // the target. Use its time for this local Ethereum call.
        vm.warp((wanted.nativeTimeMs + AGE) / 1000);
        _mintAt(reader, wanted.blockRoot, d, tdh, evidence);
        FinalizedState memory actual = reader.bridge().latest();
        require(actual.blockRoot == wanted.blockRoot && actual.stateRoot == wanted.stateRoot);
        require(actual.slot == wanted.slot && actual.height == wanted.height && actual.epoch == wanted.epoch);
        require(actual.network == wanted.network && actual.nativeTimeMs == wanted.nativeTimeMs && actual.rule == 7);
        require(actual.scheduleRoot == wanted.scheduleRoot && actual.rosterRoot == wanted.rosterRoot);
        _ratingsAt(reader, actual.blockRoot, d, rated);
    }

    function _mintAt(StateFacts reader, bytes32 blockRoot, Data memory d, uint64 tdh, bytes memory evidence) private {
        WalletTdhMint mint = new WalletTdhMint(reader.bridge(), reader.bootstrap(), reader, RULE, tdh, AGE, 1);
        WalletTdhReader.Proofs memory daily = _daily(d);
        vm.prank(d.wallet);
        uint256 before = gasleft();
        uint256 id = mint.mint(evidence, blockRoot, daily);
        emit log_named_uint("Compact link and mint gas", before - gasleft());
        emit log_named_uint(
            "Compact link and mint calldata bytes", abi.encodeCall(mint.mint, (evidence, blockRoot, daily)).length
        );
        require(mint.token().ownerOf(id) == d.wallet);
    }

    function _ratingsAt(StateFacts reader, bytes32 blockRoot, Data memory d, bool rated) private {
        (int128 nic, uint64 count, bool present) = reader.rating(blockRoot, d.person, 2, 0, d.paths[6]);
        require(nic == 36 && count == 1 && present);
        CategoryRepGate gate = new CategoryRepGate(
            reader.bridge(), reader.bootstrap(), reader, CATEGORY, rated ? int128(17) : int128(0), AGE
        );
        bytes[2] memory identity = [d.paths[3], d.paths[4]];
        (bytes32 who, bool bound) = reader.identity(blockRoot, d.wallet, identity);
        require(bound && who == d.person);
        (int128 rep,, bool hasRep) = reader.rating(blockRoot, who, 1, CATEGORY, d.paths[8]);
        require(hasRep == rated && rep == (rated ? int128(17) : int128(0)));
        if (!rated) vm.expectRevert(CategoryRepGate.Ineligible.selector);
        vm.prank(d.wallet);
        uint256 before = gasleft();
        gate.enter(blockRoot, identity, d.paths[8]);
        if (rated) {
            emit log_named_uint("Art admission at accepted root gas", before - gasleft());
            emit log_named_uint(
                "Art admission calldata bytes", abi.encodeCall(gate.enter, (blockRoot, identity, d.paths[8])).length
            );
        }
        require(gate.enteredBy(d.person) == (rated ? d.wallet : address(0)));
    }

    function testSharedRootWithNoArtRep() public {
        (CompactLink source, bytes memory evidence) = StateFactLink.bootstrap();
        require(source.latest().height == 1847);
        Data memory d = _read("fixtures/r19/state/proofnic.abi");
        require(sha256(d.record) == 0x67e775c398668b0562e5d7b06b0352ca54233122b77291f61cea262ff3308cce);
        _shared(new StateFacts(source, StateFactLink.PIN), evidence, d, 24_540, false);
        require(source.latest().height == 1895);
        // Full TypeScript update and mint request, including the signed link.
        bytes memory callData = abi.encodeCall(WalletTdhMint.mint, (evidence, source.latest().blockRoot, _daily(d)));
        require(
            callData.length == 42_052
                && keccak256(callData) == 0x66591bfe2d429bbb0f02314ef5f843b4086de4693a53c96e1b990eb6b8ffbbf4
        );
    }

    /// A different devnet history and trust anchor. The same principal and
    /// category occur on both networks. Their proofs are not interchangeable.
    function _live() private returns (StateFacts reader, bytes memory evidence, Data memory d) {
        CompactLink source;
        (source, evidence) = StateFactLink.bootstrapLive();
        reader = new StateFacts(source, StateFactLink.LIVE_PIN);
        d = _read("fixtures/r19/state/prooflive.abi");
        require(sha256(d.record) == 0xc8411d192ca2a47939173f07f7584992c2e5546eb61b472bf5a5c32ccb99a768);
        FinalizedState memory target = this.snapshot(d.record);
        require(target.blockRoot == ART_ROOT && target.height == 1855 && target.nativeTimeMs == ART_TIME);
        vm.warp((ART_TIME + AGE) / 1000);
    }

    function testSharedRootWithArtRep() public {
        (StateFacts reader, bytes memory evidence, Data memory d) = _live();
        _shared(reader, evidence, d, 24_540, true);
    }

    function _gate(StateFacts reader, int128 threshold) private returns (CategoryRepGate) {
        return new CategoryRepGate(reader.bridge(), StateFactLink.LIVE_PIN, reader, CATEGORY, threshold, AGE);
    }

    function testApplicantAdvancesAndEntersThenSharesState() public {
        (StateFacts reader, bytes memory evidence, Data memory d) = _live();
        CategoryRepGate gate = _gate(reader, 17);
        bytes[2] memory identity = [d.paths[3], d.paths[4]];
        vm.prank(d.wallet);
        uint256 before = gasleft();
        bytes32 who = gate.advanceAndEnter(evidence, ART_ROOT, identity, d.paths[8]);
        emit log_named_uint("Compact link and Art admission gas", before - gasleft());
        emit log_named_uint(
            "Compact link and Art admission calldata bytes",
            abi.encodeCall(gate.advanceAndEnter, (evidence, ART_ROOT, identity, d.paths[8])).length
        );
        require(who == d.person && gate.enteredBy(who) == d.wallet && reader.bridge().latest().height == 1855);
        (int128 nic,, bool present) = reader.rating(ART_ROOT, who, 2, 0, d.paths[6]);
        require(present && nic == 36);
        vm.expectRevert(CategoryRepGate.AlreadyEntered.selector);
        vm.prank(d.wallet);
        gate.enter(ART_ROOT, identity, d.paths[8]);
    }

    function testArtRequiresExactRatingAndRevertsFailedAdvance() public {
        (StateFacts reader, bytes memory evidence, Data memory d) = _live();
        CategoryRepGate strict = _gate(reader, 18);
        bytes[2] memory identity = [d.paths[3], d.paths[4]];
        vm.expectRevert(CategoryRepGate.Ineligible.selector);
        vm.prank(d.wallet);
        strict.advanceAndEnter(evidence, ART_ROOT, identity, d.paths[8]);
        require(reader.bridge().latest().height == 1743 && strict.enteredBy(d.person) == address(0));

        reader.bridge().advance(evidence);
        CategoryRepGate gate = _gate(reader, 17);
        // The aggregate is also 17. Its key still cannot satisfy Art.
        (int128 total,, bool present) = reader.rating(ART_ROOT, d.person, 1, bytes32(type(uint256).max), d.paths[7]);
        require(present && total == 17);
        vm.expectRevert(StateProof.WrongKey.selector);
        vm.prank(d.wallet);
        gate.enter(ART_ROOT, identity, d.paths[7]);
        bytes memory personal = vm.readFileBinary("fixtures/r19/state/prooflive-art-rating.bin");
        vm.expectRevert(StateProof.WrongKey.selector);
        vm.prank(d.wallet);
        gate.enter(ART_ROOT, identity, personal);
        bytes memory elsewhere = _read("fixtures/r19/state/proofnic.abi").paths[8];
        vm.expectRevert(StateProof.WrongBlock.selector);
        vm.prank(d.wallet);
        gate.enter(ART_ROOT, identity, elsewhere);
        require(gate.enteredBy(d.person) == address(0));
        vm.prank(d.wallet);
        gate.enter(ART_ROOT, identity, d.paths[8]);
        require(gate.enteredBy(d.person) == d.wallet);
    }

    function _encoded(bytes memory data, uint256 size, bytes32 digest) private pure {
        require(data.length == size && keccak256(data) == digest);
    }

    function testSdkLiveCalldata() public {
        (, bytes memory evidence, Data memory d) = _live();
        WalletTdhReader.Proofs memory daily = _daily(d);
        bytes[2] memory identity = [d.paths[3], d.paths[4]];
        _encoded(
            abi.encodeCall(WalletTdhMint.mint, ("", ART_ROOT, daily)),
            2404,
            0xf97d7a1345eeb9f7dc73b5884886dc62aa2f33a5c2e2bda5ab639d77e91148c5
        );
        _encoded(
            abi.encodeCall(WalletTdhMint.mint, (evidence, ART_ROOT, daily)),
            41604,
            0xb7c7daa44bd66346fcbe7896d49dbe9139a0c77353c5cd27a340879bf9d579b6
        );
        _encoded(
            abi.encodeCall(CategoryRepGate.enter, (ART_ROOT, identity, d.paths[8])),
            3076,
            0xeffa26377d808e2a026f1e6a00b869678a59a1dd14d94f9c9c69cac1b7c284ff
        );
        _encoded(
            abi.encodeCall(CategoryRepGate.advanceAndEnter, (evidence, ART_ROOT, identity, d.paths[8])),
            42340,
            0xde4fda723b3f6b86d6d3c69c832b052775da4602a15151b5fdf53a10e858f5be
        );
    }

    /// Pin the same three ABI encodings as the TypeScript client. A call
    /// can encode successfully even when an app rejects it, as with Art REP.
    function testSdkExampleCalldata() public view {
        Data memory d = _read("fixtures/r19/state/proofnic.abi");
        bytes32 root = this.snapshot(d.record).blockRoot;
        bytes memory callData = abi.encodeCall(WalletTdhMint.mint, ("", root, _daily(d)));
        require(
            callData.length == 2532
                && keccak256(callData) == 0xea2e8126d5239c6ccbe87989f7b2cdc7eb6e13f64cd4734138722a3c089b7acc
        );

        bytes[2] memory who = [d.paths[3], d.paths[4]];
        callData = abi.encodeCall(CategoryRepGate.enter, (root, who, d.paths[8]));
        require(
            callData.length == 3076
                && keccak256(callData) == 0x9e29ba9a000fcad6946167af773fd9470026c19b234563cabd960feef62919e5
        );

        root = 0xed7f6cb00b844dbd3aed343954f20c1566461e8712354eecc39e1dcb209423e9;
        bytes memory decision = vm.parseJsonBytes(vm.readFile("fixtures/r19/checked-network/history.json"), ".proposal");
        callData = abi.encodeCall(NetworkExhibit.open, (root, decision));
        require(
            callData.length == 1380
                && keccak256(callData) == 0x34b3f89b5d52ed8b141d573909360f0aecd40a2f2d181b0485f4e65a5a724e82
        );
    }
}
