// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {DailyLane} from "./DailyLane.sol";
import {DailySynchronized} from "./DailySynchronized.sol";
import {StandingVm} from "./CertifiedStanding.t.sol";
import {TrialXmss} from "./SynchronizedStanding.sol";

abstract contract DailyLaneFixture {
    StandingVm constant vm = StandingVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    struct Fixture {
        bytes32 network;
        bytes32 parent;
        bytes32[6] ids;
        bytes[6] initial;
        bytes[6] successors;
        DailySynchronized.Day[16] days_;
        uint8[16] masks;
        bytes[16] shares;
        bytes[16] records;
    }

    function inputs(string memory path) internal view returns (Fixture memory f) {
        (f.network, f.parent, f.ids, f.initial, f.successors, f.days_, f.masks, f.shares, f.records) = abi.decode(
            vm.readFileBinary(path),
            (
                bytes32,
                bytes32,
                bytes32[6],
                bytes[6],
                bytes[6],
                DailySynchronized.Day[16],
                uint8[16],
                bytes[16],
                bytes[16]
            )
        );
    }

    function deploy(Fixture memory f, bytes32 pin, bytes32 initialEnrollment) internal returns (DailyLane) {
        bytes32[16] memory hashes;
        for (uint256 i; i < 16; ++i) {
            hashes[i] = keccak256(abi.encode(f.days_[i]));
        }
        return new DailyLane(
            pin,
            f.network,
            f.parent,
            f.ids,
            initialEnrollment,
            hashes,
            vm.readFileBinary("fixtures/r19/lean-xmss/init.bin")
        );
    }

    function successor(Fixture memory f) internal pure returns (bytes32) {
        bytes memory rows =
            abi.encodePacked(keccak256("6529.Lab.DailyEnrollment.v1"), f.network, uint64(20754), uint64(8));
        for (uint256 i; i < 6; ++i) {
            rows = bytes.concat(rows, f.ids[i], keccak256(f.successors[i]));
        }
        return keccak256(rows);
    }

    function accept(DailyLane lane, Fixture memory f, uint256 i) internal {
        bytes[6] memory keys = i < 8 ? f.initial : f.successors;
        bytes32 following = i == 7 ? successor(f) : bytes32(0);
        DailySynchronized.Day memory d = f.days_[i];
        bytes memory record = lane.submit(d, keys, following, f.masks[i], f.shares[i]);
        bytes32 expected = keccak256(f.records[i]);
        require(record.length == 193 && keccak256(record) == expected && lane.recordHash(d.day) == expected);
        require(lane.nextDay() == d.day + 1 && lane.parent() == d.cycle);
    }

    function replay(string memory path, bytes32 pin, bytes32 initialEnrollment) internal returns (DailyLane lane) {
        Fixture memory f = inputs(path);
        lane = deploy(f, pin, initialEnrollment);
        require(lane.previous() == 0 && lane.parent() == f.parent && lane.term() == initialEnrollment);
        for (uint256 i; i < 16; ++i) {
            accept(lane, f, i);
            if (i == 7) require(lane.term() == successor(f));
        }
        require(lane.nextDay() == 20762 && lane.term() == 0);
        for (uint256 i; i < 6; ++i) {
            require(lane.retired(keccak256(f.initial[i])) && lane.retired(keccak256(f.successors[i])));
        }
        for (uint256 i; i < 16; ++i) {
            require(lane.recordHash(f.days_[i].day) == keccak256(f.records[i]));
        }
    }
}

contract DailyLaneTest is DailyLaneFixture {
    string constant PATH = "fixtures/r19/daily-lane.abi";
    bytes32 constant PIN = 0x73dda1803f0102ed5653e65305f395ceda233f9af9836bfb03dfb5216b454e0f;
    bytes32 constant INITIAL = 0x1a361fd65cb9e3d8003790b655440153e102bab4b5b2b9bf5bf56c19098dfa43;

    function testAllRawReceiptsAndNoSeventeenthDay() public {
        DailyLane lane = replay(PATH, PIN, INITIAL);
        Fixture memory f = inputs(PATH);
        f.days_[15].day = 20762;
        vm.expectRevert(DailyLane.WrongDay.selector);
        lane.submit(f.days_[15], f.successors, 0, 63, f.shares[15]);
    }

    function testAnchorPinsTheStartingParentEnrollmentAndFutureWeights() public {
        Fixture memory f = inputs(PATH);
        bytes32 next = successor(f);
        vm.expectRevert(DailyLane.WrongAnchor.selector);
        deploy(f, PIN, next);
        f.parent ^= bytes32(uint256(1));
        vm.expectRevert(DailyLane.WrongAnchor.selector);
        deploy(f, PIN, INITIAL);
        f.parent ^= bytes32(uint256(1));
        f.days_[15].weights[0]++;
        f.days_[15].weights[1]--;
        vm.expectRevert(DailyLane.WrongAnchor.selector);
        deploy(f, PIN, INITIAL);
    }

    function subset(bytes calldata all, uint8 mask) external pure returns (bytes memory packed) {
        for (uint256 i; i < 6; ++i) {
            if (((mask >> i) & 1) != 0) packed = bytes.concat(packed, all[i * 2264:(i + 1) * 2264]);
        }
    }

    function testSufficientSubsetsChangeRecordButPreserveContinuity() public {
        Fixture memory f = inputs(PATH);
        DailyLane lane = deploy(f, PIN, INITIAL);
        DailySynchronized.Day memory d = f.days_[0];
        require(f.masks[0] == 63 && d.totalWeight == 115934);
        bytes memory light = this.subset(f.shares[0], 0x3c);
        bytes memory heavy = this.subset(f.shares[0], 0x33);
        require(d.weights[2] + d.weights[3] + d.weights[4] + d.weights[5] == 72168);
        require(d.weights[0] + d.weights[1] + d.weights[4] + d.weights[5] == 82861);
        vm.expectRevert(DailyLane.InsufficientWeight.selector);
        lane.submit(d, f.initial, 0, 0x3c, light);
        vm.expectRevert(DailyLane.WrongShares.selector);
        lane.submit(d, f.initial, 0, 0x33, f.shares[0]);
        vm.expectRevert(DailyLane.WrongShares.selector);
        lane.submit(d, f.initial, 0, 63, heavy);
        vm.expectRevert(DailyLane.WrongShares.selector);
        lane.submit(d, f.initial, 0, 127, f.shares[0]);
        require(lane.previous() == 0 && lane.recordHash(d.day) == 0);
        bytes memory record = lane.submit(d, f.initial, 0, 0x33, heavy);
        require(keccak256(record) != keccak256(f.records[0]) && keccak256(record) == lane.recordHash(d.day));
        vm.expectRevert(DailyLane.WrongDay.selector);
        lane.submit(d, f.initial, 0, 63, f.shares[0]);
        // Day two's signature and receipt remain valid after a different sufficient subset.
        accept(lane, f, 1);
        require(keccak256(record) == lane.recordHash(d.day));
    }

    function testOnlyASignedTransitionCanChangeTheTerm() public {
        Fixture memory f = inputs(PATH);
        DailyLane lane = deploy(f, PIN, INITIAL);
        bytes32 following = successor(f);
        vm.expectRevert(DailyLane.WrongRotation.selector);
        lane.submit(f.days_[0], f.initial, following, 63, f.shares[0]);
        for (uint256 i; i < 7; ++i) {
            accept(lane, f, i);
        }
        vm.expectRevert(DailyLane.WrongRotation.selector);
        lane.submit(f.days_[7], f.initial, 0, 63, f.shares[7]);
        vm.expectRevert(DailyLane.InvalidShare.selector);
        lane.submit(f.days_[7], f.initial, INITIAL, 63, f.shares[7]);
        require(lane.nextDay() == 20753 && lane.term() == INITIAL && !lane.retired(keccak256(f.initial[0])));
        accept(lane, f, 7);
        require(lane.term() == following);
        vm.expectRevert(DailyLane.RetiredKey.selector);
        lane.submit(f.days_[8], f.initial, 0, 63, f.shares[8]);
        vm.expectRevert(DailyLane.WrongRotation.selector);
        lane.submit(f.days_[8], f.successors, following, 63, f.shares[8]);
        vm.expectRevert(DailyLane.InvalidShare.selector);
        lane.submit(f.days_[8], f.successors, 0, 63, f.shares[0]);
        accept(lane, f, 8);
    }

    function testFixedNativeTuplesAndScheduledShares() public {
        Fixture memory f = inputs(PATH);
        DailyLane lane = deploy(f, PIN, INITIAL);
        vm.expectRevert(DailyLane.WrongDay.selector);
        lane.submit(f.days_[1], f.initial, 0, 63, f.shares[1]);
        vm.expectRevert(DailyLane.WrongKeys.selector);
        lane.submit(f.days_[0], f.successors, 0, 63, f.shares[0]);
        vm.expectRevert(DailyLane.WrongLeaf.selector);
        lane.submit(f.days_[0], f.initial, 0, 63, f.shares[1]);
        // Check the last selected signature even when the others already exceed quorum.
        f.shares[0][6 * 2264 - 1] ^= 0x01;
        vm.expectRevert(DailyLane.InvalidShare.selector);
        lane.submit(f.days_[0], f.initial, 0, 63, f.shares[0]);
        f.shares[0][6 * 2264 - 1] ^= 0x01;
        f.days_[0].weights[0]++;
        f.days_[0].weights[1]--;
        vm.expectRevert(DailyLane.WrongDay.selector);
        lane.submit(f.days_[0], f.initial, 0, 63, f.shares[0]);
        vm.chainId(1);
        vm.expectRevert(TrialXmss.WrongVerifier.selector);
        lane.submit(f.days_[0], f.initial, 0, 63, f.shares[0]);
        require(lane.nextDay() == 20746 && lane.recordHash(20746) == 0 && lane.parent() == f.parent);
    }
}
