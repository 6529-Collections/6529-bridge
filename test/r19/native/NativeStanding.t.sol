// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {INativeSource, NativeStanding} from "./NativeStanding.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {WalletTdhReader} from "../../../src/r19/WalletTdhReader.sol";

interface NativeStandingVm {
    function readFileBinary(string calldata file) external view returns (bytes memory);
    function readFile(string calldata file) external view returns (string memory);
    function parseJson(string calldata json, string calldata path) external pure returns (bytes memory);
    function parseJsonBytes(string calldata json, string calldata path) external pure returns (bytes memory);
    function expectRevert(bytes4 selector) external;
    function chainId(uint256 chain) external;
    function warp(uint256 timestamp) external;
}

/// Application proofs only. The test supplies the expected finalized checkpoint
/// directly, independently of the opening. This mock never verifies finality.
contract StandingSourceMock is INativeSource {
    bytes32 public bootstrap;
    bytes32 private root;
    uint64 private epoch;
    uint64 private slot;
    uint64 private height;
    uint32 private rule;
    uint64 private stamp;

    function pin(bytes32 value) external {
        bootstrap = value;
    }

    function accept(bytes32 r, uint64 e, uint64 s, uint64 h, uint32 version, uint64 time) external {
        (root, epoch, slot, height, rule, stamp) = (r, e, s, h, version, time);
    }

    function latest() external view returns (bytes32, uint64, uint64, uint64, uint32, uint64) {
        return (root, epoch, slot, height, rule, stamp);
    }
}

contract NativeStandingTest {
    NativeStandingVm constant vm = NativeStandingVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 constant PIN = keccak256("local application test");
    bytes32 constant FIRST = 0x8e9a7c0652d788d0525590d6414306c65f79ce3c6affdc4d0cc5adf84b2c1a12;
    bytes32 constant SECOND = 0x45c357110b6e52371e95e8e587378d8368e43e7afd51d2abf6a2fcff0c86e7ab;
    bytes32 constant THIRD = 0xdc49d29d75b2d718def738caae69f1bc905f0d9f49f8aa9aba001b41ffc94e64;
    StandingSourceMock source;
    NativeStanding app;

    struct Nic {
        address wallet;
        bytes[3] paths;
    }

    struct Tdh {
        address wallet;
        bytes[3] paths;
        NativeStanding.Opening opening;
    }

    function setUp() public {
        source = new StandingSourceMock();
        source.pin(PIN);
        app = new NativeStanding(source, PIN);
    }

    function tdh(string memory file) private view returns (Tdh memory r) {
        string memory json = vm.readFile(string.concat("fixtures/r19/local-record/", file, ".json"));
        r.paths[0] = vm.parseJsonBytes(json, ".proofs[0].stateProof");
        r.paths[1] = vm.parseJsonBytes(json, ".proofs[1].stateProof");
        r.paths[2] = vm.parseJsonBytes(json, ".proofs[2].stateProof");
        string memory day = vm.readFile("fixtures/r19/local-record/opening.json");
        r.wallet = abi.decode(vm.parseJson(day, ".wallet"), (address));
        r.opening.standing = WalletTdhReader.Standing(
            abi.decode(vm.parseJson(day, ".standing.cid"), (bytes32)),
            abi.decode(vm.parseJson(day, ".standing.identityTDH"), (uint64)),
            abi.decode(vm.parseJson(day, ".standing.walletTDH"), (uint64)),
            abi.decode(vm.parseJson(day, ".standing.walletCount"), (uint8))
        );
        r.opening.index = abi.decode(vm.parseJson(day, ".index"), (uint32));
        r.opening.siblings = abi.decode(vm.parseJson(day, ".siblings"), (bytes32[]));
    }

    function testAppliedDayAndValidatorWeightAreSeparate() public {
        Tdh memory r = tdh("h16");
        source.accept(0xfddc1c8a2389d6a85ffd29ea14672356eba415114036b97a06fbed870e37d9fc, 2, 16, 16, 1, 1792459200000);
        vm.expectRevert(NativeStanding.Unavailable.selector);
        app.walletAtLatest(r.wallet, r.paths, r.opening);
        r = tdh("h24");
        source.accept(0x018c3f9c77323f45e7ecc8b59f88ccded3baeee4ff1eae35e20899e68219351c, 3, 24, 24, 1, 1792461600000);
        (uint32 cycle, uint64 wallet, uint64 identity, uint32 basis, uint64 weight, uint8 auth) =
            app.walletAtLatest(r.wallet, r.paths, r.opening);
        require(cycle == 20746 && wallet == 25663 && identity == wallet);
        require(auth == 2 && basis == 20745 && weight == 1);
        r.paths[2] = "";
        (cycle, wallet, identity, basis, weight, auth) = app.walletAtLatest(r.wallet, r.paths, r.opening);
        require(cycle == 20746 && wallet == 25663 && identity == wallet && auth == 0 && basis == 0 && weight == 0);
        source.accept(0xd9f91d07cebedf8519450bc169de3ed8f702dabb4fc5d8f2a8aaf3b77fcc0480, 8, 64, 63, 1, 1792473600000);
        vm.expectRevert(StateProof.WrongBlock.selector);
        app.walletAtLatest(r.wallet, r.paths, r.opening);
        r = tdh("h63");
        (cycle, wallet, identity, basis, weight, auth) = app.walletAtLatest(r.wallet, r.paths, r.opening);
        require(cycle == 20746 && wallet == 25663 && identity == wallet);
        require(auth == 2 && basis == cycle && weight == wallet);
    }

    function testWalletMustBelongToTheExactBlockAndList() public {
        Tdh[8] memory list = abi.decode(vm.readFileBinary("fixtures/r19/block-tdh-native-readings.abi"), (Tdh[8]));
        Tdh memory r = list[7];
        source.accept(
            0xee12de737712a874893466aaa6095081210e43e26566ab6664e54c6e8551868f, 224, 1792, 1791, 7, 1792992000000
        );
        (uint32 cycle, uint64 wallet, uint64 identity,,,) = app.walletAtLatest(r.wallet, r.paths, r.opening);
        require(cycle == 20752 && wallet == 30411 && identity == wallet);
        vm.expectRevert(NativeStanding.WrongWallet.selector);
        app.walletAtLatest(address(1), r.paths, r.opening);
        vm.expectRevert(NativeStanding.WrongWallet.selector);
        app.walletAtLatest(r.wallet, r.paths, list[0].opening);
        r.paths[2] = list[6].paths[2];
        vm.expectRevert(StateProof.WrongBlock.selector);
        app.walletAtLatest(r.wallet, r.paths, r.opening);
        r.paths[1] = list[6].paths[1];
        vm.expectRevert(StateProof.WrongBlock.selector);
        app.walletAtLatest(r.wallet, r.paths, r.opening);
    }

    /// Synthetic variant of the h24 application tree with an empty
    /// registration tree. Neither input claims this was a real block.
    function emptyRegistration(bytes calldata record, bytes[3] calldata paths)
        external
        pure
        returns (bytes32 root, bytes[3] memory modified)
    {
        bytes32[18] memory words = abi.decode(record[record.length - 576:], (bytes32[18]));
        bytes32 empty = keccak256(abi.encode(keccak256("6529.RegistrationRoot.v1"), uint64(0), bytes32(0)));
        words[7] = empty;
        root = keccak256(
            abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), keccak256(abi.encode(words)), bytes32(paths[0][6:38]))
        );
        for (uint256 i; i < 2; ++i) {
            modified[i] = bytes.concat(paths[i][:130], empty, paths[i][162:]);
        }
        modified[2] = abi.encodePacked(
            paths[2][:130],
            empty,
            paths[2][162:458],
            uint8(2),
            uint64(0),
            bytes32(0),
            paths[2][499:537],
            hex"0000000200",
            bytes32(0),
            uint32(0)
        );
    }

    function testVerifiedAbsenceOfValidatorAuthStillOpensWallet() public {
        Tdh memory r = tdh("h24");
        bytes32 root;
        (root, r.paths) = this.emptyRegistration(vm.readFileBinary("fixtures/r19/local-record/h24.bin"), r.paths);
        source.accept(root, 3, 24, 24, 1, 1792461600000);
        (uint32 cycle, uint64 wallet, uint64 identity, uint32 basis, uint64 weight, uint8 auth) =
            app.walletAtLatest(r.wallet, r.paths, r.opening);
        require(cycle == 20746 && wallet == 25663 && identity == wallet);
        require(auth == 1 && weight == 0 && basis == 0);
        r.paths[2] = hex"00";
        vm.expectRevert(StateProof.InvalidProof.selector);
        app.walletAtLatest(r.wallet, r.paths, r.opening);
    }

    function nic() private view returns (Nic[8] memory) {
        return abi.decode(vm.readFileBinary("fixtures/r19/block-nic-native-readings.abi"), (Nic[8]));
    }

    function score(Nic memory r, int128 expected) private view {
        (bytes32 who, int128 value, uint64 raters, bool bound, bool present) = app.nicAtLatest(r.wallet, r.paths);
        require(who == 0xad87ebe496a9a9c5d7b32b38868f0ce869ddc381d8182c4af984b19ea00e8204);
        require(value == expected && raters == 1 && bound && present);
    }

    function testOnlyTheLatestFinalizedNicWithNoWallClockPolicy() public {
        Nic[8] memory r = nic();
        source.accept(FIRST, 194, 1552, 1551, 6, 1792920000000);
        score(r[0], 31);
        vm.warp(2000000000);
        score(r[0], 31);
        source.accept(SECOND, 234, 1872, 1871, 7, 1793016000000);
        score(r[5], 27);
        vm.expectRevert(StateProof.WrongBlock.selector);
        app.nicAtLatest(r[0].wallet, r[0].paths);
        source.accept(THIRD, 250, 2000, 1999, 7, 1793054400000);
        score(r[7], 36);
        vm.expectRevert(StateProof.WrongKey.selector);
        app.nicAtLatest(address(1), r[7].paths);
        r[7].paths[2] = r[5].paths[2];
        vm.expectRevert(StateProof.WrongBlock.selector);
        app.nicAtLatest(r[7].wallet, r[7].paths);
    }

    function testPinMetadataChainAndRules() public {
        Nic memory r = nic()[0];
        vm.expectRevert(NativeStanding.WrongSource.selector);
        new NativeStanding(source, bytes32(0));
        vm.expectRevert(NativeStanding.WrongSource.selector);
        new NativeStanding(source, bytes32(uint256(1)));
        vm.expectRevert(NativeStanding.Unavailable.selector);
        app.nicAtLatest(r.wallet, r.paths);
        source.accept(FIRST, 194, 1552, 1551, 8, 1792920000000);
        vm.expectRevert(NativeStanding.UnsupportedRule.selector);
        app.nicAtLatest(r.wallet, r.paths);
        source.accept(FIRST, 194, 1552, 1552, 6, 1792920000000);
        vm.expectRevert(NativeStanding.WrongCheckpoint.selector);
        app.nicAtLatest(r.wallet, r.paths);
        source.accept(FIRST, 194, 1552, 1551, 6, 1792920000001);
        vm.expectRevert(NativeStanding.WrongCheckpoint.selector);
        app.nicAtLatest(r.wallet, r.paths);
        source.accept(FIRST, 194, 1552, 1551, 6, 1792920000000);
        source.pin(0);
        vm.expectRevert(NativeStanding.WrongSource.selector);
        app.nicAtLatest(r.wallet, r.paths);
        source.pin(PIN);
        vm.chainId(11155111);
        vm.expectRevert(NativeStanding.WrongSource.selector);
        app.nicAtLatest(r.wallet, r.paths);
    }
}

/// Synthetic StateProof v1 trees distinguish no binding, no total and a
/// stored zero. Only these tests build a state instead of using node output.
contract NativePresenceTest {
    NativeStandingVm constant vm = NativeStandingVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    address constant WALLET = 0x1111111111111111111111111111111111111111;
    bytes32 constant ID = 0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa;
    StandingSourceMock source;
    NativeStanding app;

    function setUp() public {
        bytes32 pin = keccak256("synthetic local application proof");
        source = new StandingSourceMock();
        source.pin(pin);
        app = new NativeStanding(source, pin);
    }

    function prefix(bytes32 top, uint64 n) private returns (bytes memory) {
        bytes32[18] memory w;
        w[0] = keccak256("6529.State.v2");
        w[1] = keccak256("synthetic network");
        w[2] = bytes32(uint256(6));
        w[3] = bytes32(uint256(1551));
        w[4] = bytes32(uint256(1792920000000));
        w[5] = bytes32(uint256(194));
        w[6] = keccak256(abi.encode(keccak256("6529.AppStateRoot.v1"), n, top));
        bytes32 root =
            keccak256(abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), keccak256(abi.encode(w)), bytes32(0)));
        source.accept(root, 194, 1552, 1551, 6, 1792920000000);
        return abi.encodePacked(
            hex"411400010001",
            bytes32(0),
            w[1],
            uint32(6),
            uint64(1551),
            uint64(1792920000000),
            uint64(194),
            w[6],
            new bytes(328),
            uint8(1),
            n,
            top
        );
    }

    function path(bytes memory key) private pure returns (bytes32) {
        return keccak256(abi.encodePacked(keccak256("6529.StatePath.v1"), key));
    }

    function leaf(bytes memory key, bytes memory value) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.StateLeaf.v1"), path(key), keccak256(value)));
    }

    function node(bytes32 a, bytes32 b) private pure returns (bytes32) {
        return keccak256(abi.encode(keccak256("6529.StateNode.v1"), a, b));
    }

    function member(bytes memory head, bytes memory key, bytes memory value, bytes memory tail)
        private
        pure
        returns (bytes memory)
    {
        require(key.length <= 128 && value.length <= 4096);
        return abi.encodePacked(head, uint32(key.length), key, uint8(1), uint32(value.length), value, tail);
    }

    function one(bytes32 sibling) private pure returns (bytes memory) {
        return abi.encodePacked(hex"00010100", uint256(1) << 255, uint32(1), sibling);
    }

    function two(bytes32 sibling, bytes32 binding) private pure returns (bytes memory) {
        return abi.encodePacked(hex"00030100", uint256(5) << 253, uint32(2), sibling, binding);
    }

    function tree(bool stored, uint8 via, uint8 status) private returns (bytes[3] memory proofs) {
        // Paths for these three fixed keys start with 0, 100 and 101 respectively.
        bytes memory a = abi.encodePacked(hex"0102", WALLET);
        bytes memory b = abi.encodePacked(hex"0101", ID);
        bytes memory c = abi.encodePacked(hex"070401", ID, uint8(2), bytes32(0));
        bytes memory binding = abi.encodePacked(hex"01020001", ID, via, new bytes(37));
        bytes memory person =
            abi.encodePacked(hex"0101000101", status, uint64(1), WALLET, new bytes(16), uint8(1), new bytes(9));
        bytes memory total = abi.encodePacked(hex"07040001", int128(0), uint64(2));
        bytes32 left = leaf(a, binding);
        bytes32 personLeaf = leaf(b, person);
        bytes32 scoreLeaf = leaf(c, total);
        bytes32 right = stored ? node(node(personLeaf, scoreLeaf), 0) : personLeaf;
        bytes memory head = prefix(node(left, right), stored ? 3 : 2);
        proofs[0] = member(head, a, binding, one(right));
        proofs[1] = member(head, b, person, stored ? two(scoreLeaf, left) : one(left));
        if (stored) {
            proofs[2] = member(head, c, total, two(personLeaf, left));
        } else {
            // Terminal OTHER at depth one, with the principal leaf occupying that subtree.
            proofs[2] = abi.encodePacked(
                head, uint32(68), c, hex"0000010301", path(b), keccak256(person), uint256(1) << 255, uint32(1), left
            );
        }
    }

    function testMissingBindingNeedsAnExplicitProof() public {
        bytes[3] memory proofs;
        proofs[0] =
            abi.encodePacked(prefix(0, 0), uint32(22), hex"0102", WALLET, hex"0000000200", bytes32(0), uint32(0));
        (bytes32 p, int128 score, uint64 count, bool bound, bool present) = app.nicAtLatest(WALLET, proofs);
        require(p == 0 && score == 0 && count == 0 && !bound && !present);
        proofs[2] = hex"01";
        vm.expectRevert(NativeStanding.WrongIdentity.selector);
        app.nicAtLatest(WALLET, proofs);
    }

    function testAbsentInvalidAndStoredZeroAreThreeDifferentResults() public {
        bytes[3] memory proofs = tree(false, 7, 1);
        (bytes32 p, int128 score, uint64 count, bool bound, bool present) = app.nicAtLatest(WALLET, proofs);
        require(p == ID && score == 0 && count == 0 && bound && !present);
        proofs[2] = "";
        vm.expectRevert(StateProof.InvalidProof.selector);
        app.nicAtLatest(WALLET, proofs);
        proofs = tree(true, 7, 1);
        (p, score, count, bound, present) = app.nicAtLatest(WALLET, proofs);
        require(p == ID && score == 0 && count == 2 && bound && present);
    }

    function testOnlyImportedBindingsOfActivePeople() public {
        bytes[3] memory proofs = tree(true, 1, 1);
        vm.expectRevert(NativeStanding.WrongIdentity.selector);
        app.nicAtLatest(WALLET, proofs);
        proofs = tree(true, 7, 2);
        vm.expectRevert(NativeStanding.WrongIdentity.selector);
        app.nicAtLatest(WALLET, proofs);
    }
}
