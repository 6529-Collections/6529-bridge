// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeRoster as R} from "./NativeRoster.sol";
import {CheckpointBls} from "../CheckpointBls.sol";
import {CheckpointVm} from "../CheckpointFixture.sol";

contract RosterHarness {
    R.Day private d;
    mapping(uint64 => mapping(bytes32 => bool)) private seen;
    bytes32 private constant NETWORK = 0x211c06817975fda5fc2f3eb0325213704222abfa195e0bfa14c7b302e3457387;

    function open(uint32 day, bytes32 trusted, R.Entry[] calldata entries) external {
        R.install(d, day, trusted, entries);
    }

    function id(uint256 i) external view returns (bytes32) {
        require(d.keys[d.ids[i]].length == 128);
        return d.ids[i];
    }

    function check(bytes32 root, uint64 w, uint64 x, uint64 f) external view {
        require(d.root == root && d.w == w && d.x == x && d.f == f);
    }

    function mark(uint64 epoch, uint256 index) external {
        seen[epoch][d.ids[index]] = true;
    }

    function draw(uint64 slot, bytes32 mix, uint256 index, uint64 oldest) external view returns (bool) {
        return R.proposer(d, NETWORK, slot, mix, d.ids[index], seen, uint32(slot / 288 + 1), oldest);
    }

    function due(uint64 slot, bytes32 mix) external view returns (uint32[] memory) {
        return R.committee(d, NETWORK, slot, mix);
    }
}

contract NativeRosterTest {
    CheckpointVm private constant vm = CheckpointVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    RosterHarness private roster;
    bytes32 private constant INITIAL = 0xe3eb059744c79df667465c0fff978892f26cf58eb0b1137713c954767e2cc05a;
    bytes32 private constant MIX = 0x509f3dc595ed6db6e3df063f4cacd4042cce37ad8f46859a359e73c5dac216d8;

    function setUp() public {
        roster = new RosterHarness();
    }

    // Six public validator keys from the offline devnet. Each later list
    // keeps these accounts and key IDs in the same order.
    function entries() private pure returns (R.Entry[] memory a) {
        a = new R.Entry[](6);
        a[0] = R.Entry(
            0x000000000000000000000000c5110785395c6ef3494634df9e569ff84a576db3,
            true,
            false,
            0x0d58e03cbd1c2ab2bc5a5a6ac2b7a90df5476bd75012357acbf967e10ded57ce,
            hex"964bd3f4576b76ce381272c61e51d372910a09d32149de41f86a842c20347103f2fee0503ac70c9ec6d496f27737cf3b",
            hex"164bd3f4576b76ce381272c61e51d372910a09d32149de41f86a842c20347103f2fee0503ac70c9ec6d496f27737cf3b000eaac39b10af64280143b77fcee8e2d03f0549261121439eff8db1c5658597b5142264a77904c804d4fa9d3ab50f6b",
            1
        );
        a[1] = R.Entry(
            0x00000000000000000000000068aae21c2e2235a0e4130a2a27baa1a3bd5a2f13,
            true,
            false,
            0x24fda37170472b5ef7e137041327e4490daa1f5eaf373c9ad5c15e48047a4cbb,
            hex"8373c30f91c1a54e9e2e6822ed4b52ed4efd4bd8a6e3561b17f7d94cf5874fa0aa09a79f3f272b4cdbbbf7f8badba5f4",
            hex"0373c30f91c1a54e9e2e6822ed4b52ed4efd4bd8a6e3561b17f7d94cf5874fa0aa09a79f3f272b4cdbbbf7f8badba5f40a886facaa1835dbf771289c9cef2aed29c2a5b6fd1afd46b46c673268b10e9f899df06f8783fc0af9de03b30397b7d9",
            1
        );
        a[2] = R.Entry(
            0x00000000000000000000000051e08cf35958b2f2b19ff4453f871fb3a14fe284,
            true,
            false,
            0x57a9ea9799e962e6c051353cc02ad04c2a76a9b7fc1e5135cf538ba6457ebf75,
            hex"a0afcea3bafc809344d572851bbe85404086934f481eb72fba6495b28d2b2c0eeac08c454976012ec62a5fa9dc930ef9",
            hex"00afcea3bafc809344d572851bbe85404086934f481eb72fba6495b28d2b2c0eeac08c454976012ec62a5fa9dc930ef918d12a084ac6570e3c645bb0e648ebc163347dd1842f586d3c3b5f982e00ff7318b029d904cb5c9e727c79d4764ca3c6",
            1
        );
        a[3] = R.Entry(
            0x000000000000000000000000de1983b941aff062b7451059ec6d5cc116114af0,
            true,
            false,
            0x7d0977188717a22618e2f2f2f6064e5848c532f88893cf769ef380b47cd8e49b,
            hex"8e79ce5b0f6ae741c24157f82f89d84bec478b6a12d3eb6f33c4b361e054c6dff3730a92baf68fb99bdddca01662788c",
            hex"0e79ce5b0f6ae741c24157f82f89d84bec478b6a12d3eb6f33c4b361e054c6dff3730a92baf68fb99bdddca01662788c0cefaad7423ad05b1b4f5a9751d8b3ee13a2336219736791b3e83f1cf3d2e7a47cc9a9f09ebe71dec32f12667fbf0b1c",
            1
        );
        a[4] = R.Entry(
            0x000000000000000000000000e3a260d620c50db5c35e9102aa6b9adb5027c167,
            true,
            false,
            0xd7e7bae11482a16bfaf82e9e6df6d0cdf3b9a6c2fb44f5f73ecc4142c5db1e84,
            hex"90f55dc23d26f4f1e35ef18e55696d74567dfc5b5f32c6dd4fb86337c74b435544a8c966854cc3ca3f6c8f99463c3765",
            hex"10f55dc23d26f4f1e35ef18e55696d74567dfc5b5f32c6dd4fb86337c74b435544a8c966854cc3ca3f6c8f99463c376508f2d08cd315424011591817ba15b0a4c290434ccf9ca3847be966ef2d2b8ee84e2df0f872b2b16884c1a2a9babebbee",
            1
        );
        a[5] = R.Entry(
            0x000000000000000000000000e8d0fedb5fce900ff55f01ed05a566b33356bfd9,
            true,
            false,
            0xdd862b15adda21b668773446c5df35d1f205fc88b95b667cf1e01970d8784617,
            hex"95a9bcbd076030692ddcc206bfb6d5c25111e9f476e98b879295d679f28343f47a6129b1031c094c43f4250934dfe7dc",
            hex"15a9bcbd076030692ddcc206bfb6d5c25111e9f476e98b879295d679f28343f47a6129b1031c094c43f4250934dfe7dc0ab49ff0a2d2b464b51ff495b348611bf07313539ae95f597935d564e3f94d02aa42bd21303fd11982afcc47fec0b7b5",
            1
        );
    }

    function openDay(uint32 day, bytes32 root, uint64[6] memory weights) private {
        R.Entry[] memory a = entries();
        uint64 w;
        for (uint256 i; i < 6; ++i) {
            a[i].weight = weights[i];
            w += weights[i];
        }
        roster.open(day, root, a);
        roster.check(root, w, w, 0);
    }

    // Compare the eight slots with the Validator's EpochDraw::due and
    // authenticated header proposer. A zero due byte denotes an empty slot,
    // otherwise it is one plus the roster index.
    function compare(uint64 first, bytes32 mix, bytes8 committees, bytes8 makers, uint64 oldest) private view {
        for (uint64 i; i < 8; ++i) {
            uint32[] memory due = roster.due(first + i, mix);
            uint8 seat = uint8(committees[i]);
            if (seat == 0) require(due.length == 0);
            else require(due.length == 1 && due[0] == seat - 1);
            if (first + i > 0) require(!roster.draw(first + i, mix, uint8(makers[i]), oldest));
        }
    }

    function testGenesis() public {
        R.Entry[] memory a = entries();
        roster.open(20746, INITIAL, a);
        roster.check(INITIAL, 6, 6, 0);
        for (uint256 i; i < a.length; ++i) {
            require(roster.id(i) == a[i].keyId);
        }
        compare(0, MIX, hex"0002010300050406", hex"0003040401000300", 0);
        vm.expectRevert(R.WrongRoster.selector);
        roster.open(20746, INITIAL, a);
    }

    function testRuleThreeTransitionAndRetention() public {
        openDay(
            20748,
            0x45f630949afdbf30925a1bd845fcbbb57ea9eb5c7c094837b83ac20ec53b309a,
            [uint64(16082), 17339, 19564, 23590, 21974, 19464]
        );
        compare(
            576,
            0xb5130e5c9b83f71cf5a5d41e419a66dc4c6c2e947eec9a2ea9791113723e1aea,
            hex"0004010500060203",
            hex"0404020304050400",
            70
        );
        // A partial window would incorrectly filter the primary at epoch 74.
        // At epoch 77, [70,73] is fully retained and the same voters now qualify.
        roster.mark(70, 0);
        roster.mark(70, 1);
        roster.mark(70, 4);
        roster.mark(70, 5);
        require(!roster.draw(592, 0x7d704a6bf8a0f19bafa7e979b764b1d703287e01c23d5789ded5f3dec8f5e113, 3, 70));
        rejected(592, 0x7d704a6bf8a0f19bafa7e979b764b1d703287e01c23d5789ded5f3dec8f5e113, 3, 67);
        require(!roster.draw(616, 0xaf496d0f02b6a7ce8f288be8065eeae6b7b8fd7939634e9e5a6260b10068cae6, 4, 70));
    }

    function testRuleFourMovesRosterSlot() public {
        openDay(
            20749,
            0x08b9e7d0c61145eddfc4459df968f6bba1f51cdd084649840200036893aa19d4,
            [uint64(16277), 16561, 20203, 23916, 22785, 19900]
        );
        compare(
            864,
            0x37ea148ad2f0af053e36b33aa5e197ffa5c05b89498c742e38dc00d182897f1e,
            hex"0006050400010302",
            hex"0401050303030302",
            101
        );
        rejected(864, 0x37ea148ad2f0af053e36b33aa5e197ffa5c05b89498c742e38dc00d182897f1e, 0, 101);
    }

    function testRuleEighteen() public {
        openDay(
            20763,
            0x90a135af7fe6af30cfa4190499f11ff861c59f6b346924759edde806d80a9153,
            [uint64(18120), 21973, 28426, 31817, 31817, 27013]
        );
        compare(
            4896,
            0x15ebb7e62593e95376427bc1623f9a6329031d01a28e2aa48856412475041093,
            hex"0003060100040205",
            hex"0102040200050505",
            605
        );
    }

    function testFirstObservedBackup() public {
        openDay(
            20751,
            0x66060c50932be740be062cf041829b67398d3edfa468229e22c0678bd9b68f6c,
            [uint64(14959), 17485, 21555, 24893, 24426, 21212]
        );
        for (uint256 i; i < 6; ++i) {
            roster.mark(181, i);
        }
        require(!roster.draw(1509, 0xe8b4794a531c95207014eec5128fa078dbf288b277d64894b1f34fa94e83cc94, 1, 181));
        require(roster.draw(1509, 0xe8b4794a531c95207014eec5128fa078dbf288b277d64894b1f34fa94e83cc94, 0, 181));
        rejected(1509, 0xe8b4794a531c95207014eec5128fa078dbf288b277d64894b1f34fa94e83cc94, 2, 181);
    }

    function testSecondObservedBackup() public {
        openDay(
            20760,
            0x042c4c7dd87378dd8d19f3a1578cb2e0e4c00d80f52fb45f62e274bd00270119,
            [uint64(17713), 20402, 26339, 29748, 28788, 25826]
        );
        for (uint256 i; i < 6; ++i) {
            roster.mark(513, i);
        }
        require(!roster.draw(4141, 0xbd028feaf0289748b0909082a0d68138c77a7d093c3c2826dae645d0a92099c8, 4, 510));
        require(roster.draw(4141, 0xbd028feaf0289748b0909082a0d68138c77a7d093c3c2826dae645d0a92099c8, 5, 510));
    }

    function rejected(uint64 slot, bytes32 mix, uint256 index, uint64 oldest) private {
        vm.expectRevert(R.WrongProposer.selector);
        roster.draw(slot, mix, index, oldest);
    }

    function five() private {
        // Independent five-leaf LT-sum example. Seat 0 is first-day, 1 is
        // inactive and seats 3 and 4 belong to the same account.
        R.Entry[] memory src = entries();
        R.Entry[] memory a = new R.Entry[](5);
        uint64[5] memory weights = [uint64(4), 1, 2, 1, 2];
        for (uint256 i; i < 5; ++i) {
            a[i] = src[i];
            a[i].weight = weights[i];
            a[i].first = i == 0;
            a[i].active = i > 1;
        }
        a[3].account = a[4].account;
        bytes32 root = 0xaf29219af54885a9c27a5ff1df4d50a3d527ff5406eef3f7e55e18dc29d080f3;
        roster.open(20750, root, a);
        roster.check(root, 10, 5, 4);
    }

    function testFiveSeatsAndWindowEdges() public {
        five();
        roster.mark(136, 2);
        roster.mark(137, 0);
        roster.mark(140, 1);
        roster.mark(141, 2);
        // Seen weight is exactly half. Primary draws over all, backup over seen.
        require(!roster.draw(1154, 0, 2, 137));
        require(roster.draw(1154, 0, 0, 137));
        rejected(1154, 0, 1, 137);
        // Count all five keys once across the epoch, including inactive and first.
        uint256 mask;
        for (uint64 slot = 1152; slot < 1160; ++slot) {
            uint32[] memory indices = roster.due(slot, 0);
            require(indices.length <= 1);
            if (indices.length == 1) mask |= 1 << indices[0];
        }
        require(mask == 31);
    }

    function testRosterSlotAndBackupAccount() public {
        five();
        // Each of seats 3 and 4 has the same account. With only 4 seen,
        // 3's backup set is empty even though 4 is a distinct key.
        roster.mark(137, 4);
        require(!roster.draw(1153, 0, 3, 137));
        rejected(1153, 0, 4, 137);
        rejected(1153, 0, 1, 137);
    }

    function testIncompleteWindowAndRepeatedVotes() public {
        five();
        roster.mark(137, 0);
        roster.mark(138, 0);
        roster.mark(140, 2);
        require(!roster.draw(1155, 0, 2, 137));
        require(roster.draw(1155, 0, 0, 137));
        require(!roster.draw(1155, 0, 0, 138));
        require(roster.draw(1155, 0, 1, 138));
    }

    function wrong(R.Entry[] memory a) private {
        vm.expectRevert(R.WrongRoster.selector);
        roster.open(20746, INITIAL, a);
    }

    function testRejectIncorrectRoster() public {
        R.Entry[] memory a = entries();
        vm.expectRevert(R.WrongRoster.selector);
        roster.open(20747, INITIAL, a);
        wrong(new R.Entry[](0));
        wrong(new R.Entry[](33));
        a[0].first = true;
        wrong(a);
        a[0].active = false;
        wrong(a);
        a = entries();
        a[2].weight++;
        wrong(a);
        a = entries();
        a[5].account = a[4].account;
        wrong(a);
        a = entries();
        a[1] = a[0];
        wrong(a);
        a = entries();
        a[1].keyId ^= bytes32(uint256(1));
        wrong(a);
        a = entries();
        a[2].uncompressed[1] ^= 0x01;
        vm.expectRevert(CheckpointBls.InvalidPoint.selector);
        roster.open(20746, INITIAL, a);
    }
}
