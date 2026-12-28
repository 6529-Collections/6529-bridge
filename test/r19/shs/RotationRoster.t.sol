// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeRoster} from "../native/NativeRoster.sol";
import {NativeRelay} from "../native/NativeRelay.sol";
import {NativeFfg} from "../native/NativeFfg.sol";
import {PrefixVm} from "./BlsWindow.t.sol";
import {RotationRoster} from "./RotationRoster.sol";

/// Local list and selection tests. The supplied mix and mask are examples.
/// No state opening or signed transition between these lists is assumed.
contract RotationRosterTest {
    PrefixVm private constant VM = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant SIX = 0x546a03764b223c974ea672ff8cab16dbdb7f625859638741f3306cf1b6021dc0;
    bytes32 private constant FIVE = 0x2c39a883cdc5040dbb6e0807931c3488508230b4ac7530c46dbb74b69b9cb9ed;
    bytes32 private constant NETWORK = 0x09995f2c82ec54757eddd4333903fa98688dc9b0f166fe9cb87ba50001dc0c26;
    bytes32 private constant SEED = bytes32(uint256(1));
    RotationRoster private lists;

    function setUp() public {
        lists = new RotationRoster();
    }

    // Decode the first three components. Prefix replay tests exercise the
    // trailing frame array separately.
    function listsFrom(bytes memory data) private pure returns (NativeRoster.Entry[] memory entries) {
        (,, entries) = abi.decode(data, (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[]));
    }

    function six() private view returns (NativeRoster.Entry[] memory) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/prefix-02.abi");
        require(sha256(data) == 0x3ef527996ad968260c5d7a7aae64af41a3ac191fe6f1e00a8b7808e49ffdb91d);
        return listsFrom(data);
    }

    function alternate() private view returns (NativeRoster.Entry[] memory) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/prefix.abi");
        require(sha256(data) == 0x1347ecc8cf5b4313d4d1219dae38976f641b8ecf8d5fd94a875923e3d0d829f6);
        return listsFrom(data);
    }

    // A five-key synthetic list with four accounts. Key 0 is first-day,
    // key 1 is inactive, and the last key shares key 3's account.
    function five() private view returns (NativeRoster.Entry[] memory entries) {
        NativeRoster.Entry[] memory base = six();
        entries = new NativeRoster.Entry[](5);
        uint64[5] memory weights = [uint64(4), 1, 2, 1, 2];
        for (uint256 i; i < 5; ++i) {
            entries[i] = base[i];
            entries[i].weight = weights[i];
            entries[i].first = i == 0;
            entries[i].active = i > 1;
        }
        entries[4].account = entries[3].account;
    }

    function testPermissionlessCacheAndDistinctDays() public {
        NativeRoster.Entry[] memory entries = six();
        VM.prank(address(0x11));
        lists.install(20747, SIX, entries);
        VM.prank(address(0x22));
        lists.install(20747, SIX, entries);
        lists.install(20748, FIVE, five());
        require(lists.dayOf(SIX) == 20747 && lists.dayOf(FIVE) == 20748);
        require(lists.accountCount(SIX) == 6 && lists.accountCount(FIVE) == 4);
        bytes32[] memory ids = lists.ids(SIX);
        for (uint32 i; i < 6; ++i) {
            require(ids[i] == entries[i].keyId);
            require(lists.activeWeight(SIX, i) == entries[i].weight);
        }
        NativeFfg.Weights memory w = lists.weights(SIX);
        require(w.present && w.w == 106500 && w.x == w.w && w.f == 0);
        w = lists.weights(FIVE);
        require(w.present && w.w == 10 && w.x == 5 && w.f == 4);
        require(lists.activeWeight(FIVE, 0) == 0 && lists.activeWeight(FIVE, 1) == 0);
        require(lists.activeWeight(FIVE, 2) == 2);
        VM.expectRevert(RotationRoster.WrongDuty.selector);
        lists.activeWeight(FIVE, 5);
    }

    function testOtherListForSameDayCannotDisplaceOriginal() public {
        NativeRoster.Entry[] memory other = alternate();
        bytes32 alternative = 0xae5dfb39fc5d29f76743042e6ce97affe1d67c265d556ee9b40f1d743c60cd3b;
        lists.install(20747, alternative, other);
        VM.expectRevert(RotationRoster.UnknownList.selector);
        lists.weights(SIX);
        lists.install(20747, SIX, six());
        require(lists.ids(SIX)[0] != lists.ids(alternative)[0]);
        VM.expectRevert(RotationRoster.WrongList.selector);
        lists.install(20747, SIX, other);
        require(lists.ids(alternative)[0] == other[0].keyId);
    }

    function testRejectedOpeningAndChangedResubmission() public {
        NativeRoster.Entry[] memory entries = six();
        VM.expectRevert(NativeRoster.WrongRoster.selector);
        lists.install(20748, SIX, entries);
        ++entries[4].weight;
        VM.expectRevert(NativeRoster.WrongRoster.selector);
        lists.install(20747, SIX, entries);
        VM.expectRevert(RotationRoster.UnknownList.selector);
        lists.ids(SIX);
        --entries[4].weight;
        lists.install(20747, SIX, entries);
        VM.expectRevert(RotationRoster.WrongList.selector);
        lists.install(20748, SIX, entries);
        entries[4].uncompressed[0] ^= 0x01;
        VM.expectRevert(RotationRoster.WrongList.selector);
        lists.install(20747, SIX, entries);
        entries[4].uncompressed[0] ^= 0x01;
        lists.install(20747, SIX, entries);
    }

    function testListBounds() public {
        NativeRoster.Entry[] memory entries = six();
        NativeRoster.Entry[] memory one = new NativeRoster.Entry[](1);
        one[0] = entries[0];
        bytes32 root = 0x341a010e6d63a6901e71fce7d14d5fd41e33cb23ef23f30928a267b0a37456f8;
        lists.install(20747, root, one);
        require(lists.proposerAt(root, NETWORK, 288, SEED, 0, 0) == one[0].keyId);
        VM.expectRevert(RotationRoster.WrongList.selector);
        lists.install(20747, SIX, new NativeRoster.Entry[](0));
        VM.expectRevert(RotationRoster.WrongList.selector);
        lists.install(20747, SIX, new NativeRoster.Entry[](9));
        VM.expectRevert(RotationRoster.WrongList.selector);
        lists.install(20746, SIX, entries);
        NativeRoster.Entry[] memory other = alternate();
        NativeRoster.Entry[] memory eight = new NativeRoster.Entry[](8);
        for (uint256 i; i < 8; ++i) {
            NativeRoster.Entry memory item = i < 6 ? entries[i] : other[i - 6];
            uint256 j = i;
            while (j != 0 && eight[j - 1].keyId > item.keyId) {
                eight[j] = eight[j - 1];
                --j;
            }
            eight[j] = item;
        }
        root = 0x0697410be6acab2d3549bd66759b3d3157a5dc2f97cfaf8a150a159a26820f04;
        lists.install(20748, root, eight);
        uint256 mask;
        for (uint64 slot = 576; slot < 584; ++slot) {
            uint32[] memory due = lists.committeeAt(root, NETWORK, slot, SEED);
            require(due.length == 1);
            mask |= 1 << due[0];
        }
        require(mask == 255);
    }

    function rejected(bytes32 root, uint64 slot, uint32 index, uint32 mask) private {
        VM.expectRevert(RotationRoster.WrongDuty.selector);
        lists.proposerAt(root, NETWORK, slot, SEED, index, mask);
    }

    function testDayAndMaskBoundaries() public {
        lists.install(20747, SIX, six());
        lists.install(20748, FIVE, five());
        rejected(SIX, 287, 0, 0);
        rejected(SIX, 576, 4, 0);
        rejected(FIVE, 575, 4, 0);
        rejected(FIVE, 864, 4, 0);
        rejected(SIX, 288, 3, 63);
        rejected(FIVE, 615, 0, 31);
        rejected(FIVE, 616, 1, 32);
        rejected(FIVE, 616, 5, 0);
        VM.expectRevert(RotationRoster.WrongDuty.selector);
        lists.committeeAt(SIX, NETWORK, 576, SEED);
        VM.expectRevert(RotationRoster.WrongDuty.selector);
        lists.committeeAt(FIVE, NETWORK, 575, SEED);
    }

    function testProposersAndCompleteWindow() public {
        lists.install(20747, SIX, six());
        lists.install(20748, FIVE, five());
        bytes32[] memory ids = lists.ids(SIX);
        require(lists.proposerAt(SIX, NETWORK, 288, SEED, 3, 0) == ids[3]);
        require(lists.proposerAt(SIX, NETWORK, 575, SEED, 5, 0) == ids[5]);
        ids = lists.ids(FIVE);
        // Slot 576 is a roster slot. An ordinary hash with mix 2 would pick 0.
        require(lists.proposerAt(FIVE, NETWORK, 576, bytes32(uint256(2)), 1, 0) == ids[1]);
        require(lists.proposerAt(FIVE, NETWORK, 615, SEED, 0, 0) == ids[0]);
        require(lists.proposerAt(FIVE, NETWORK, 616, SEED, 1, 0) == ids[1]);
        require(lists.proposerAt(FIVE, NETWORK, 616, SEED, 2, 5) == ids[2]);
        rejected(FIVE, 616, 1, 5);
        // Seen weights 4+1 equal half, so key 4 remains eligible. At 4+2
        // only keys 0 and 2 may propose, including the first-day key.
        require(lists.proposerAt(FIVE, NETWORK, 618, SEED, 4, 3) == ids[4]);
        require(lists.proposerAt(FIVE, NETWORK, 618, SEED, 0, 5) == ids[0]);
        rejected(FIVE, 618, 4, 5);
        // Roster slots ignore the filter even when seen weight exceeds half.
        require(lists.proposerAt(FIVE, NETWORK, 640, SEED, 0, 30) == ids[0]);
        require(lists.proposerAt(FIVE, NETWORK, 863, SEED, 4, 30) == ids[4]);
    }

    function testRotationCommittee() public {
        lists.install(20748, FIVE, five());
        // Zero means empty, other bytes are one plus the index.
        bytes8 expected = hex"0001000304000502";
        for (uint64 i; i < 8; ++i) {
            uint32[] memory due = lists.committeeAt(FIVE, NETWORK, 576 + i, SEED);
            if (expected[i] == 0) require(due.length == 0);
            else require(due.length == 1 && due[0] + 1 == uint8(expected[i]));
        }
    }
}
