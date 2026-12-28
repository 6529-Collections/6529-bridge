// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {Outbox as List} from "../../src/Outbox.sol";
import {StateProof} from "../../src/r19/StateProof.sol";
import {WalletTdhReader as Reader} from "../../src/r19/WalletTdhReader.sol";
import {IdentityCheckpoints} from "./IdentityCheckpoints.sol";

interface WalletTdhVm {
    function readFile(string calldata) external view returns (string memory);
    function parseJsonBytes(string calldata, string calldata) external pure returns (bytes memory);
    function parseJsonBytes32(string calldata, string calldata) external pure returns (bytes32);
    function parseJsonUint(string calldata, string calldata) external pure returns (uint256);
    function parseJsonAddress(string calldata, string calldata) external pure returns (address);
    function toString(uint256) external pure returns (string memory);
    function warp(uint256) external;
    function expectRevert(bytes4) external;
    function expectRevert(bytes calldata) external;
}

/// The Rust exporter supplies StateProof v1 witnesses at two synthetic roots. Neither root has a finality proof.
contract WalletTdhReaderTest {
    WalletTdhVm private constant vm = WalletTdhVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant NETWORK = bytes32(type(uint256).max / 255 * 7);
    IdentityCheckpoints private pins;
    Reader private reader;

    struct Fixture {
        Reader.Query q;
        Reader.Proofs proofs;
        uint64 sourceTime;
        bytes32 exportHash;
    }

    function setUp() public {
        pins = new IdentityCheckpoints();
        reader = new Reader(pins, NETWORK);
    }

    function sample(uint32 cycle, uint32 index) private view returns (Fixture memory f) {
        string memory json = vm.readFile("fixtures/r19/standing/reference.json");
        string memory n = vm.toString(cycle - 1);
        string memory p = string.concat(".proofs[", n, "].");
        string memory day = string.concat(".days[", n, "].");
        f.q.blockRoot = vm.parseJsonBytes32(json, string.concat(p, "blockRoot"));
        f.q.height = uint64(vm.parseJsonUint(json, string.concat(p, "height")));
        f.sourceTime = uint64(vm.parseJsonUint(json, string.concat(p, "nativeTime")) / 1000);
        f.exportHash = vm.parseJsonBytes32(json, string.concat(".cycleRoots[", n, "]"));
        f.q.cycle = cycle;
        f.q.tdhRuleId = vm.parseJsonBytes32(json, string.concat(day, "tdhRuleId"));
        f.proofs.meta = vm.parseJsonBytes(json, string.concat(p, "metaProof"));
        f.proofs.day = vm.parseJsonBytes(json, string.concat(p, "dayProof"));
        f.proofs.index = index;
        // The third leaf advances without a sibling on the first level.
        require(vm.parseJsonUint(json, string.concat(day, "walletCount")) == 3);
        bytes32[3] memory leaves;
        for (uint256 i; i < 3; ++i) {
            string memory row = string.concat(day, "wallets[", vm.toString(i), "].");
            address wallet = vm.parseJsonAddress(json, string.concat(row, "wallet"));
            Reader.Standing memory info = Reader.Standing(
                vm.parseJsonBytes32(json, string.concat(row, "cid")),
                uint64(vm.parseJsonUint(json, string.concat(row, "identityTDH"))),
                uint64(vm.parseJsonUint(json, string.concat(row, "walletTDH"))),
                uint8(vm.parseJsonUint(json, string.concat(row, "walletCount")))
            );
            if (i == index) {
                f.q.wallet = wallet;
                f.proofs.standing = info;
            }
            leaves[i] = keccak256(
                abi.encode(
                    keccak256("6529.TdhWalletLeaf.v1"),
                    wallet,
                    info.cid,
                    info.identityTDH,
                    info.walletTDH,
                    info.walletCount
                )
            );
        }
        if (index == 2) {
            f.proofs.siblings = new bytes32[](1);
            f.proofs.siblings[0] = List.node(leaves[0], leaves[1]);
        } else {
            f.proofs.siblings = new bytes32[](2);
            f.proofs.siblings[0] = leaves[index ^ 1];
            f.proofs.siblings[1] = leaves[2];
        }
    }

    function accept(Fixture memory f) private {
        vm.warp(f.sourceTime);
        pins.accept(NETWORK, f.q.blockRoot, f.q.height, f.sourceTime);
    }

    function testDailyWalletAndConsolidation() external {
        for (uint32 cycle = 1; cycle <= 2; ++cycle) {
            accept(sample(cycle, 0));
            for (uint32 index; index < 3; ++index) {
                Fixture memory f = sample(cycle, index);
                Reader.Result memory r = reader.current(f.q, f.proofs, 60);
                require(
                    r.query.wallet == f.q.wallet && r.query.blockRoot == f.q.blockRoot && r.query.height == f.q.height
                );
                require(r.query.cycle == cycle && r.query.tdhRuleId == f.q.tdhRuleId && r.sourceTime == f.sourceTime);
                require(r.boundary == uint64(cycle) * 1 days && r.tdhExportHash == f.exportHash);
                require(r.standing.walletTDH == (index == 0 ? 60 : index == 1 ? 40 : 12));
                require(r.standing.walletCount == (index == 2 ? 1 : 2));
                require(r.standing.cid == bytes32(type(uint256).max / 255 * (index == 2 ? 0xc2 : 0xc1)));
                require(r.standing.identityTDH == (index == 2 ? 12 : cycle == 1 ? 91 : 125));
            }
        }
    }

    function testAppliedCycleAndCurrentBlockAreIndependent() external {
        Fixture memory first = sample(1, 1);
        Fixture memory second = sample(2, 1);
        accept(first);
        accept(second);
        vm.expectRevert(Reader.WrongSnapshot.selector);
        reader.current(first.q, first.proofs, type(uint64).max);
        require(reader.historical(first.q, first.proofs).standing.identityTDH == 91);
        second.q.cycle = 1;
        vm.expectRevert(Reader.WrongCycle.selector);
        reader.current(second.q, second.proofs, 60);
        second.q.cycle = 2;
        vm.warp(second.sourceTime + 60);
        require(reader.current(second.q, second.proofs, 60).standing.identityTDH == 125);
        vm.warp(second.sourceTime + 61);
        vm.expectRevert(Reader.StaleSnapshot.selector);
        reader.current(second.q, second.proofs, 60);
    }

    function testRejectMixedDayAndWalletWitnesses() external {
        Fixture memory first = sample(1, 0);
        Fixture memory second = sample(2, 0);
        accept(second);
        bytes memory day = second.proofs.day;
        second.proofs.day = first.proofs.day;
        vm.expectRevert(StateProof.WrongBlock.selector);
        reader.historical(second.q, second.proofs);
        second.proofs.day = day;
        second.proofs.standing = first.proofs.standing;
        vm.expectRevert(Reader.WrongWallet.selector);
        reader.historical(second.q, second.proofs);
        second.proofs.siblings = first.proofs.siblings;
        vm.expectRevert(Reader.WrongWallet.selector);
        reader.historical(second.q, second.proofs);
    }

    // Rebuild just the synthetic block used by standing_export.rs, whose unused words are zero.
    function fixtureRoot(bytes calldata witness) external pure returns (bytes32) {
        bytes calldata fields = witness[38:458];
        bytes32[18] memory words;
        words[0] = keccak256("6529.State.v2");
        words[1] = bytes32(fields[:32]);
        words[2] = bytes32(uint256(uint32(bytes4(fields[32:36]))));
        words[3] = bytes32(uint256(uint64(bytes8(fields[36:44]))));
        words[4] = bytes32(uint256(uint64(bytes8(fields[44:52]))));
        words[6] = bytes32(fields[60:92]);
        words[7] = bytes32(fields[92:124]);
        words[9] = bytes32(fields[156:188]);
        words[10] = bytes32(fields[188:220]);
        return keccak256(
            abi.encode(keccak256("6529.BlockRoot.v1"), uint16(1), keccak256(abi.encode(words)), bytes32(witness[6:38]))
        );
    }

    function testDayAndExportMustAgreeEvenUnderAcceptedRoot() external {
        Fixture memory f = sample(1, 0);
        require(this.fixtureRoot(f.proofs.meta) == f.q.blockRoot);
        // Change only tdhExportHash in both witnesses and accept the resulting test block.
        // The state paths still verify. The applied day now disagrees with the export.
        f.proofs.meta[38 + 156] ^= 0x01;
        f.proofs.day[38 + 156] ^= 0x01;
        f.q.blockRoot = this.fixtureRoot(f.proofs.meta);
        accept(f);
        vm.expectRevert(Reader.WrongExport.selector);
        reader.historical(f.q, f.proofs);
    }

    function testRejectDifferentBlockRuleDespiteValidStatePaths() external {
        Fixture memory f = sample(1, 0);
        f.proofs.meta[38 + 35] = 0x12;
        f.proofs.day[38 + 35] = 0x12;
        f.q.blockRoot = this.fixtureRoot(f.proofs.meta);
        accept(f);
        vm.expectRevert(Reader.WrongSnapshot.selector);
        reader.historical(f.q, f.proofs);
    }

    function testRejectMissingProofs() external {
        Fixture memory f = sample(1, 0);
        accept(f);
        bytes memory meta = f.proofs.meta;
        f.proofs.meta = "";
        vm.expectRevert(StateProof.InvalidProof.selector);
        reader.historical(f.q, f.proofs);
        f.proofs.meta = meta;
        bytes memory day = f.proofs.day;
        f.proofs.day = "";
        vm.expectRevert(StateProof.InvalidProof.selector);
        reader.historical(f.q, f.proofs);
        f.proofs.day = day;
        f.proofs.siblings = new bytes32[](0);
        vm.expectRevert(bytes("depth"));
        reader.historical(f.q, f.proofs);
    }

    function testBindNetworkHeightRuleAndRequestedWallet() external {
        Fixture memory f = sample(1, 0);
        accept(f);
        Reader wrong = new Reader(pins, bytes32(uint256(1)));
        vm.expectRevert(Reader.WrongSnapshot.selector);
        wrong.historical(f.q, f.proofs);
        ++f.q.height;
        vm.expectRevert(Reader.WrongSnapshot.selector);
        reader.historical(f.q, f.proofs);
        --f.q.height;
        bytes32 rule = f.q.tdhRuleId;
        f.q.tdhRuleId = 0;
        vm.expectRevert(Reader.WrongExport.selector);
        reader.historical(f.q, f.proofs);
        f.q.tdhRuleId = rule;
        f.q.wallet = 0x2222222222222222222222222222222222222222;
        vm.expectRevert(Reader.WrongWallet.selector);
        reader.historical(f.q, f.proofs);
    }
}
