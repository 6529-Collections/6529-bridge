// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {DailySynchronized} from "./DailySynchronized.sol";
import {TrialXmss} from "./SynchronizedStanding.sol";
import {StandingVm} from "./CertifiedStanding.t.sol";

abstract contract DailyFixture {
    StandingVm constant vm = StandingVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 constant ANCHOR = 0xe8dda2efc8b5b0137f39c6c84f293d2007e3de329201c84bb43e23e13afb3207;

    struct Fixture {
        bytes32 network;
        bytes32[6] ids;
        bytes[6] initial;
        bytes[6] successors;
        DailySynchronized.Day[6] days_;
        bytes[6] signatures;
        bytes renewal;
    }

    DailySynchronized reader;

    function inputs() internal view returns (Fixture memory f) {
        bytes memory data = vm.readFileBinary("fixtures/r19/daily-synchronized.abi");
        (f.network, f.ids, f.initial, f.successors, f.days_, f.signatures, f.renewal) =
            abi.decode(data, (bytes32, bytes32[6], bytes[6], bytes[6], DailySynchronized.Day[6], bytes[6], bytes));
    }

    function deploy(Fixture memory f) internal returns (DailySynchronized) {
        bytes32[6] memory hashes;
        for (uint256 i; i < 6; ++i) {
            hashes[i] = keccak256(abi.encode(f.days_[i]));
        }
        return new DailySynchronized(
            ANCHOR, f.network, f.ids, f.initial, hashes, vm.readFileBinary("fixtures/r19/lean-xmss/init.bin")
        );
    }

    function setUp() public virtual {
        Fixture memory f = inputs();
        vm.startPrank(0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266);
        reader = deploy(f);
        vm.stopPrank();
        require(address(reader) == 0x5FbDB2315678afecb367f032d93F642f64180aa3);
        require(reader.keyPin() == keccak256(abi.encode(f.network, f.ids, uint64(20745), f.initial)));
    }

    function accept(Fixture memory f, uint256 i) internal {
        reader.submit(f.days_[i], 63, f.signatures[i]);
        require(reader.latest() == keccak256(abi.encode(f.days_[i])) && reader.nextDay() == 20746 + i);
    }
}

contract DailySynchronizedTest is DailyFixture {
    function testSixDaysAndOneTimelyRenewal() public {
        Fixture memory f = inputs();
        accept(f, 0);
        vm.expectRevert(DailySynchronized.WrongDay.selector);
        reader.submit(f.days_[0], 63, f.signatures[0]);
        accept(f, 1);
        vm.expectRevert(DailySynchronized.WrongRenewal.selector);
        reader.renew(f.successors, f.renewal);
        accept(f, 2);
        vm.expectRevert(DailySynchronized.WrongRenewal.selector);
        reader.submit(f.days_[3], 63, f.signatures[3]);
        reader.renew(f.successors, f.renewal);
        require(
            reader.renewed() && reader.keyPin() == keccak256(abi.encode(f.network, f.ids, uint64(20748), f.successors))
        );
        vm.expectRevert(DailySynchronized.WrongRenewal.selector);
        reader.renew(f.successors, f.renewal);
        accept(f, 3);
        accept(f, 4);
        accept(f, 5);
        f.days_[5].day = 20751;
        vm.expectRevert(DailySynchronized.WrongDay.selector);
        reader.submit(f.days_[5], 63, f.signatures[5]);
    }

    function subset(bytes calldata all, uint8 mask) external pure returns (bytes memory packed) {
        for (uint256 i; i < 6; ++i) {
            if (((mask >> i) & 1) != 0) packed = bytes.concat(packed, all[i * 2264:(i + 1) * 2264]);
        }
    }

    function testFourSeatsCanPassOrFailByWeight() public {
        Fixture memory f = inputs();
        DailySynchronized.Day memory d = f.days_[0];
        require(d.totalWeight == 115033);
        require(d.weights[2] + d.weights[3] + d.weights[4] + d.weights[5] == 72192);
        require(d.weights[0] + d.weights[1] + d.weights[4] + d.weights[5] == 81660);
        bytes memory light = this.subset(f.signatures[0], 0x3c);
        bytes memory heavy = this.subset(f.signatures[0], 0x33);
        vm.expectRevert(DailySynchronized.InsufficientWeight.selector);
        reader.submit(d, 0x3c, light);
        vm.expectRevert(DailySynchronized.WrongShares.selector);
        reader.submit(d, 63, heavy);
        vm.expectRevert(DailySynchronized.WrongShares.selector);
        reader.submit(d, 0x33, f.signatures[0]);
        require(reader.nextDay() == 20745 && reader.latest() == 0);
        reader.submit(d, 0x33, heavy);
        accept(f, 1);
    }

    function testNoChangeOfDayWeightOrDomain() public {
        Fixture memory f = inputs();
        DailySynchronized other = deploy(f);
        vm.expectRevert(DailySynchronized.InvalidShare.selector);
        other.submit(f.days_[0], 63, f.signatures[0]);
        vm.expectRevert(DailySynchronized.WrongDay.selector);
        reader.submit(f.days_[1], 63, f.signatures[1]);
        vm.expectRevert(DailySynchronized.WrongDuty.selector);
        reader.submit(f.days_[0], 63, f.renewal);
        f.days_[0].weights[0]++;
        f.days_[0].weights[1]--;
        vm.expectRevert(DailySynchronized.WrongDay.selector);
        reader.submit(f.days_[0], 63, f.signatures[0]);
        vm.chainId(1);
        vm.expectRevert(TrialXmss.WrongVerifier.selector);
        reader.submit(f.days_[0], 63, f.signatures[0]);
        require(reader.nextDay() == 20745 && other.latest() == 0);
    }

    function testRenewalUsesEveryFreshKeyAndTheReservedLeaf() public {
        Fixture memory f = inputs();
        accept(f, 0);
        accept(f, 1);
        accept(f, 2);
        bytes memory partialRenewal = this.subset(f.renewal, 31);
        vm.expectRevert(DailySynchronized.WrongShares.selector);
        reader.renew(f.successors, partialRenewal);
        vm.expectRevert(DailySynchronized.WrongDuty.selector);
        reader.renew(f.successors, f.signatures[2]);
        vm.expectRevert(DailySynchronized.WrongKeys.selector);
        reader.renew(f.initial, f.renewal);
        bytes memory original = f.successors[0];
        f.successors[0] = f.successors[1];
        vm.expectRevert(DailySynchronized.WrongKeys.selector);
        reader.renew(f.successors, f.renewal);
        f.successors[1] = original;
        vm.expectRevert(DailySynchronized.InvalidShare.selector);
        reader.renew(f.successors, f.renewal);
        require(!reader.renewed() && reader.nextDay() == 20748);
    }
}
