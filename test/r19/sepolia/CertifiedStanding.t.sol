// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {RecoveryReplay, CertifiedStanding, StandingBase} from "./CertifiedStanding.sol";
import {HashCheckpoint} from "./HashCheckpoint.sol";

interface StandingVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function warp(uint256 timestamp) external;
    function roll(uint256 height) external;
    function chainId(uint256 id) external;
    function expectRevert(bytes4 reason) external;
    function startPrank(address sender) external;
    function stopPrank() external;
}

contract CertifiedStandingTest {
    StandingVm constant vm = StandingVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    uint64 constant START = 1798022736;

    struct Step {
        uint64 elapsed;
        address target;
        bytes data;
    }

    struct Run {
        bytes32[47] roots;
        Step[] steps;
    }

    RecoveryReplay feed;
    CertifiedStanding reader;

    function inputs() private view returns (Run memory r) {
        (r.roots, r.steps) = abi.decode(vm.readFileBinary("fixtures/r19/certified-standing.abi"), (bytes32[47], Step[]));
        require(r.steps.length == 18);
    }

    function setUp() public {
        Run memory r = inputs();
        vm.warp(START);
        vm.startPrank(0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266);
        feed = new RecoveryReplay(r.roots);
        reader = new CertifiedStanding(feed);
        vm.stopPrank();
        require(address(feed) == 0x5FbDB2315678afecb367f032d93F642f64180aa3, "feed");
        require(address(reader) == 0xe7f1725E7734CE288F8367e1Bb143E90bb3F0512, "app");
    }

    function callStep(Step memory step) private {
        require(step.target == address(reader) || step.target == address(feed));
        (bool success, bytes memory reason) = step.target.call(step.data);
        if (!success) {
            assembly ("memory-safe") {
                revert(add(reason, 32), mload(reason))
            }
        }
    }

    function run(Run memory r, uint256 from, uint256 end) private {
        for (uint256 i = from; i < end; i++) {
            vm.warp(START + r.steps[i].elapsed);
            vm.roll(100 + i);
            callStep(r.steps[i]);
        }
    }

    function expectFailure(Step memory step, bytes4 selector) private {
        require(step.target == address(reader));
        (bool ok, bytes memory err) = step.target.call(step.data);
        require(!ok && bytes4(err) == selector);
    }

    function same(StandingBase.Ratings memory o, bytes32 root, uint64 height, int128 nic) private pure {
        require(o.checkpoint.height == height && o.checkpoint.root == root);
        require(o.checkpoint.scheduled == START + (height - 8) * 8);
        require(o.observedBlock == o.checkpoint.certifiedBlock + 1 && o.principal != 0);
        require(o.nic == nic && o.rep == 17);
    }

    function applied(bytes32 root, uint64 height, int128 nic) private view {
        StandingBase.Observation memory o = reader.historical(root);
        same(o.ratings, root, height, nic);
        require(reader.TDH_DAY() == 20772 && o.appliedWalletTDH == 90000 && o.dayBoundary == 0);
    }

    function testLifetimeAndFinalityAreDifferentClocks() public {
        Run memory r = inputs();
        run(r, 0, 6);
        same(reader.atTip(180), r.roots[4], 12, 31);
        vm.warp(START + 212);
        same(reader.atTip(180), r.roots[4], 12, 31);
        vm.warp(START + 213);
        vm.expectRevert(StandingBase.Expired.selector);
        reader.atTip(180);
        same(reader.atTip(1800), r.roots[4], 12, 31);

        run(r, 6, 12);
        vm.expectRevert(StandingBase.Unavailable.selector);
        reader.atTip(1800);
        expectFailure(r.steps[4], StandingBase.WrongCheckpoint.selector);
        run(r, 12, 13);
        vm.expectRevert(StandingBase.Unavailable.selector);
        reader.atTip(1800);
        run(r, 13, 14);
        vm.expectRevert(StandingBase.Expired.selector);
        reader.atTip(180);
        same(reader.atTip(1800), r.roots[28], 36, 27);

        run(r, 14, 18);
        same(reader.atTip(180), r.roots[38], 46, 36);
        applied(r.roots[4], 12, 31);
        applied(r.roots[28], 36, 27);
        // Timestamp of the Sepolia block first seen finalized through both providers.
        vm.warp(START + 516);
        vm.expectRevert(StandingBase.Expired.selector);
        reader.atTip(180);
        same(reader.atTip(1800), r.roots[38], 46, 36);
        // Local observation time of that finality sample, rounded up.
        vm.warp(START + 1308);
        same(reader.atTip(1800), r.roots[38], 46, 36);
        vm.warp(START + 2104);
        same(reader.atTip(1800), r.roots[38], 46, 36);
        vm.warp(START + 2105);
        vm.expectRevert(StandingBase.Expired.selector);
        reader.atTip(1800);
        applied(r.roots[38], 46, 36);
    }

    function testNoPublicationUntilBothChecksPass() public {
        Run memory r = inputs();
        run(r, 0, 4);
        expectFailure(r.steps[5], StandingBase.Unavailable.selector);
        Step memory submission = r.steps[4];
        // The final signature ends before 16 bytes of ABI padding.
        submission.data[submission.data.length - 17] ^= 0x01;
        expectFailure(submission, HashCheckpoint.InvalidSignature.selector);
        submission.data[submission.data.length - 17] ^= 0x01;
        submission.data[36] ^= 0x01;
        expectFailure(submission, StandingBase.WrongCheckpoint.selector);
        submission.data[36] ^= 0x01;
        vm.warp(START + 31);
        expectFailure(submission, StandingBase.FutureCheckpoint.selector);
        vm.warp(START + 1833);
        expectFailure(submission, StandingBase.Expired.selector);
        vm.expectRevert(StandingBase.Unavailable.selector);
        reader.atTip(1800);
    }

    function testReplayNeverRenewsAndPolicyIsBounded() public {
        Run memory r = inputs();
        run(r, 0, 6);
        expectFailure(r.steps[4], StandingBase.AlreadyRecorded.selector);
        expectFailure(r.steps[5], StandingBase.AlreadyRecorded.selector);
        vm.expectRevert(StandingBase.WrongProfile.selector);
        reader.atTip(1801);
        vm.chainId(1);
        vm.expectRevert(StandingBase.WrongProfile.selector);
        reader.atTip(180);
        expectFailure(r.steps[4], StandingBase.WrongProfile.selector);
    }
}
