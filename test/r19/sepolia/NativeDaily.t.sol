// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {CheckpointBls} from "../CheckpointBls.sol";
import {StandingVm} from "./CertifiedStanding.t.sol";
import {DailySynchronized} from "./DailySynchronized.sol";
import {DailyProof, DailyWallet} from "./DailyWallet.sol";
import {NativeDaily} from "./NativeDaily.sol";

contract NativeDailyTest {
    StandingVm constant vm = StandingVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    // Recorded at local deployment after day 20748, before the first new daily certificate.
    bytes32 constant ANCHOR = 0x44a027499eafea3d8e5f8cbcf086f9a5260e6d980384ae1f20aedfad5470594f;

    struct Step {
        DailySynchronized.Day d;
        DailyProof.Header h;
        NativeDaily.Vote vote;
        address wallet;
        DailyProof.Opening proof;
    }

    NativeDaily feed;
    DailyWallet reader;

    function inputs() private view returns (NativeDaily.Start memory initial, Step[8] memory steps) {
        return abi.decode(vm.readFileBinary("fixtures/r19/native-daily.abi"), (NativeDaily.Start, Step[8]));
    }

    function setUp() public {
        (NativeDaily.Start memory initial,) = inputs();
        vm.startPrank(0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266);
        feed = new NativeDaily(ANCHOR, initial, vm.readFileBinary("fixtures/r19/lean-xmss/init.bin"));
        reader = new DailyWallet(address(feed));
        vm.stopPrank();
        require(address(feed) == 0x5FbDB2315678afecb367f032d93F642f64180aa3);
        require(address(reader) == 0xe7f1725E7734CE288F8367e1Bb143E90bb3F0512);
        require(feed.lastCycle() == initial.prior && feed.latest() == 0 && feed.nextDay() == 20749);
    }

    function submit(Step memory s) private {
        feed.submit(s.d, s.h, s.vote);
    }

    function testEightDaysAdvanceFromOnePriorCycle() public {
        (, Step[8] memory steps) = inputs();
        uint64[8] memory scores = [uint64(11011), 11442, 12366, 12552, 13217, 13916, 14075, 14777];
        for (uint256 i; i < 8; ++i) {
            Step memory s = steps[i];
            require(s.d.basis == feed.lastCycle() && s.wallet == steps[0].wallet);
            vm.expectRevert(DailyWallet.WrongDay.selector);
            reader.atLatest(s.d, s.h, s.wallet, s.proof);
            submit(s);
            require(feed.latest() == keccak256(abi.encode(s.d)) && feed.nextDay() == 20750 + i);
            require(reader.atLatest(s.d, s.h, s.wallet, s.proof).walletTDH == scores[i]);
            vm.expectRevert(NativeDaily.WrongDay.selector);
            submit(s);
            if (i > 0) {
                Step memory old = steps[i - 1];
                vm.expectRevert(DailyWallet.WrongDay.selector);
                reader.atLatest(old.d, old.h, old.wallet, old.proof);
            }
        }
        steps[7].d.day = 20757;
        vm.expectRevert(NativeDaily.WrongDay.selector);
        submit(steps[7]);
    }

    function testBothFamiliesMustMatchAndTheCommitteeCannotChange() public {
        (, Step[8] memory steps) = inputs();
        Step memory first = steps[0];
        first.vote.pubkeys[0] ^= 0x01;
        vm.expectRevert(NativeDaily.WrongKeys.selector);
        submit(first);
        first.vote.pubkeys[0] ^= 0x01;
        first.vote.signatures[3] = 0x01;
        vm.expectRevert(NativeDaily.WrongDuty.selector);
        submit(first);
        first.vote.signatures[3] = 0x00;
        first.d.weights[0]++;
        first.d.totalWeight++;
        vm.expectRevert(NativeDaily.InvalidShare.selector);
        submit(first);
        first.d.weights[0]--;
        first.d.totalWeight--;
        first.vote.aggregate = steps[1].vote.aggregate;
        first.vote.affine = steps[1].vote.affine;
        vm.expectRevert(CheckpointBls.BadSignature.selector);
        submit(first);
        require(feed.latest() == 0 && feed.nextDay() == 20749);
    }

    function testNoGapNoReanchorNoMissingShares() public {
        (, Step[8] memory steps) = inputs();
        vm.expectRevert(NativeDaily.WrongDay.selector);
        submit(steps[1]);
        Step memory first = steps[0];
        first.d.basis ^= bytes32(uint256(1));
        vm.expectRevert(NativeDaily.WrongDay.selector);
        submit(first);
        first.d.basis ^= bytes32(uint256(1));
        first.h.walletCount++;
        vm.expectRevert(DailyProof.WrongHeader.selector);
        submit(first);
        first.h.walletCount--;
        first.vote.signatures = new bytes(5 * 2264);
        vm.expectRevert(NativeDaily.WrongDuty.selector);
        submit(first);
        require(feed.latest() == 0 && feed.nextDay() == 20749);
    }
}
