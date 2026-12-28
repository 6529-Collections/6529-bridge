// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CompactLink} from "../compact/CompactLink.sol";
import {LinkProofs} from "../compact/LinkProofs.sol";
import {FinalizedState} from "./IStateBridge.sol";
import {StateFactLink} from "./StateFactLink.sol";
import {StateFacts} from "./StateFacts.sol";
import {NativeFactsBase} from "./StateFacts.t.sol";
import {PackedFacts} from "./PackedFacts.sol";
import {StateProof} from "../../../src/r19/StateProof.sol";
import {WalletTdhReader as Tdh} from "../../../src/r19/WalletTdhReader.sol";

/// Separate signed synthetic Rule 7 history. Unlike proofnic, this principal
/// received an Art rating. The verifier's initial h1743 pin is a trust input.
contract StateFactsPositiveTest is NativeFactsBase {
    bytes32 private constant END = 0x3530154ce666c9b87c320f0c3970a5c5db4e50c86a6720f33e46ad4470efc9b0;
    address private constant SUBJECT = address(bytes20(hex"940a0704c52a8f434ac3bf7fa23e2135d8747c59"));
    PackedFacts private packed;

    function setUp() public override {
        (CompactLink source, bytes memory evidence) = StateFactLink.bootstrapLive();
        require(source.latest().epoch == 218);
        reader = new StateFacts(source, StateFactLink.LIVE_PIN);
        packed = new PackedFacts(reader);
        (bytes[] memory keys, bytes[] memory paths,) = _bundle();
        vm.expectRevert(StateFacts.WrongSnapshot.selector);
        reader.values(END, keys, paths);
        bytes memory callData = abi.encodeCall(source.advance, (evidence));
        require(
            callData.length == 39268
                && keccak256(callData) == 0x45dc3b59b8143abfede7163e651d311c5fffb7511ffc6dbafac53442afce81f9
        );
        FinalizedState memory end = source.advance(evidence);
        require(end.network == 0xbba7d395f170bb143ba61667a68af37dead6985f574efdaeca43d4ded484bd26);
        require(end.blockRoot == END && end.height == 1855 && end.slot == 1856 && end.epoch == 232);
        require(end.rule == 7 && end.nativeTimeMs == 1793011200000);
        require(end.stateRoot == 0xa0556f4e12bd0636695dbcbb815841638d827fe2c3267e1e2100c9b71bb6d0d8);
        require(end.scheduleRoot == 0x08d0c3145789d2d361d59f14e83a8204cf4b2e771874f888fc0cbdbe8703b43c);
        require(end.rosterRoot == 0x7c58987f3207ac54e61aa958a12ab813fc20c73dfa37f105a9e42eb4b29d794c);
    }

    function _bundle() private view returns (bytes[] memory keys, bytes[] memory paths, Tdh.Proofs memory daily) {
        bytes memory encoded = vm.readFileBinary("fixtures/r19/state/prooflive.abi");
        require(sha256(encoded) == 0x8461a1aff6c3f8af336d9c78a79a17c6430ada118644b0f766940ee20d9185bb);
        (bytes memory record, address wallet, bytes32 p, bytes32 c, bytes[] memory original, Leaf memory leaf) =
            abi.decode(encoded, (bytes, address, bytes32, bytes32, bytes[], Leaf));
        require(sha256(record) == 0xc8411d192ca2a47939173f07f7584992c2e5546eb61b472bf5a5c32ccb99a768);
        require(wallet == SUBJECT && p == PERSON && c == CATEGORY && original.length == 12);
        bytes[] memory shared = _keys();
        keys = new bytes[](13);
        paths = new bytes[](13);
        for (uint256 i; i < original.length; ++i) {
            keys[i] = shared[i];
            paths[i] = original[i];
        }
        // The networks have different wallets even though their test IDs match.
        keys[2] = abi.encodePacked(hex"0c12", bytes12(0), SUBJECT);
        keys[3] = abi.encodePacked(hex"0102", SUBJECT);
        keys[12] = abi.encodePacked(hex"0701", RATER, hex"0101", PERSON, CATEGORY);
        paths[12] = vm.readFileBinary("fixtures/r19/state/prooflive-art-rating.bin");
        require(sha256(paths[12]) == 0xdd59e900c5e2cd552b1b9bca073fa0ff9f6434fed65980b807d9acb8604e1d4b);
        daily = Tdh.Proofs(paths[0], paths[1], leaf.standing, leaf.index, leaf.siblings);
    }

    function testGenesisDigestAloneCannotPinCompactStart() public {
        bytes memory data = vm.readFileBinary("fixtures/r19/state/prooflive-link.abi");
        (CompactLink.Start memory start, CompactLink.Point memory initial,) =
            abi.decode(data, (CompactLink.Start, CompactLink.Point, bytes));
        LinkProofs helper = new LinkProofs();
        require(address(helper).codehash == 0x4eab1959c7cd26e854b3f16a03c800fd61edfd69d52793d650a8003cf97baebf);
        vm.expectRevert(CompactLink.BadBootstrap.selector);
        new CompactLink(StateFactLink.LIVE_START, start, initial, helper);
    }

    function testSamePersonWalletTdhArtRepAndNic() public view {
        (, bytes[] memory paths, Tdh.Proofs memory daily) = _bundle();
        (bytes32 p, bool bound) = reader.identity(END, SUBJECT, [paths[3], paths[4]]);
        require(bound && p == PERSON);
        (uint32 cycle,, Tdh.Standing memory entry) = reader.walletTdh(END, SUBJECT, daily);
        require(cycle == 20752 && entry.walletCount == 1 && entry.identityTDH == 24540 && entry.walletTDH == 24540);
        (int128 score, uint64 raters, bool stored) = reader.rating(END, p, 1, ALL, paths[7]);
        require(stored && raters == 1 && score == 17);
        (score, raters, stored) = reader.rating(END, p, 1, CATEGORY, paths[8]);
        require(stored && raters == 1 && score == 17);
        (score, raters, stored) = reader.rating(END, p, 2, 0, paths[6]);
        require(stored && raters == 1 && score == 36);
    }

    function testEqualScoresStillRequireExactKeyAndNetwork() public {
        (, bytes[] memory paths,) = _bundle();
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.rating(END, PERSON, 1, ALL, paths[8]);
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.rating(END, PERSON, 1, CATEGORY, paths[7]);
        vm.expectRevert(StateProof.WrongKey.selector);
        reader.rating(END, PERSON, 1, CATEGORY, paths[12]);
        (bytes[] memory other,) = _proofs();
        vm.expectRevert(StateProof.WrongBlock.selector);
        reader.rating(END, PERSON, 1, CATEGORY, other[8]);
    }

    function _check(bytes[] memory results) private pure {
        require(results.length == 13);
        for (uint256 i; i < 13; ++i) {
            require(results[i].length > 0);
        }
        require(keccak256(results[5]) == keccak256(abi.encodePacked(hex"010a0001", SUBJECT)));
        require(keccak256(results[6]) == keccak256(abi.encodePacked(hex"07040001", int128(36), uint64(1))));
        require(keccak256(results[7]) == keccak256(abi.encodePacked(hex"07040001", int128(17), uint64(1))));
        require(keccak256(results[8]) == keccak256(results[7]));
        require(keccak256(results[9]) == keccak256(abi.encodePacked(hex"07050001", uint32(3), "art", uint64(1804))));
        // Each direct wallet rating has no grant and index zero in its own list.
        require(
            keccak256(results[10])
                == keccak256(abi.encodePacked(hex"07010001", int64(36), uint64(1845), uint8(0), uint32(0)))
        );
        require(
            keccak256(results[12])
                == keccak256(abi.encodePacked(hex"07010001", int64(17), uint64(1804), uint8(0), uint32(0)))
        );
    }

    function testMeasureThirteenPositiveReads() public {
        (bytes[] memory keys, bytes[] memory paths,) = _bundle();
        bytes memory request = abi.encodeCall(reader.values, (END, keys, paths));
        require(
            request.length == 15012
                && keccak256(request) == 0x3693929de836c91cee0a8858334c6e29b0f5c306d4202d0065de379e808550b5
        );
        _check(abi.decode(_measure(reader, "R7 positive thirteen", request), (bytes[])));
    }

    function testMeasureThirteenPackedPositiveReads() public {
        (bytes[] memory keys, bytes[] memory paths,) = _bundle();
        bytes memory packet = new PackedFacts(reader).pack(keys, paths);
        require(
            packet.length == 5436
                && keccak256(packet) == 0x0d79c30e647daaa186ebfac8c93b7b6d9c6ecf3afbc294a430cc541f2c403370
        );
        bytes memory request = abi.encodeCall(packed.values, (END, keys, packet));
        require(
            request.length == 7364
                && keccak256(request) == 0x93e6573fe99d6b7bb5665f35ce657ec5ce6ff1d7632af263564a099c0a55bb70
        );
        bytes memory response = _measureCall(address(packed), "R7 packed positive thirteen", request);
        _check(abi.decode(response, (bytes[])));
        require(keccak256(response) == keccak256(abi.encode(reader.values(END, keys, paths))));
    }
}
