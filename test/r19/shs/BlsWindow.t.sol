// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {BlsWindow} from "./BlsWindow.sol";
import {NativeRelay} from "../native/NativeRelay.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {NativeDuty} from "./NativeDuty.sol";

interface PrefixVm {
    function readFileBinary(string calldata file) external view returns (bytes memory);
    function expectRevert(bytes4 selector) external;
    function prank(address relayer) external;
}

library PrefixFixture {
    PrefixVm internal constant VM = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 internal constant PIN = 0x9e6c02434ef6cb98338e99a47d4a6f7e23471ee19055fbda4acad31ea1e61782;
    bytes32 internal constant HEAD = 0x78be6d34d74cedf7b16f181d9789a8663aed39818f4121aed61c2c31b453ae45;

    function load()
        internal
        view
        returns (
            NativeRelay.Start memory,
            NativeRoster.Entry[] memory,
            NativeRoster.Entry[] memory,
            NativeEvidence.Frame[] memory
        )
    {
        bytes memory abiPrefix = VM.readFileBinary("fixtures/r19/shs/prefix.abi");
        require(sha256(abiPrefix) == 0x1347ecc8cf5b4313d4d1219dae38976f641b8ecf8d5fd94a875923e3d0d829f6);
        return
            abi.decode(
                abiPrefix, (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[])
            );
    }

    function relay(BlsWindow window, NativeEvidence.Frame[] memory frames, uint256 end) internal {
        uint256 start = window.height();
        while (start < end) {
            uint256 count = end - start > 12 ? 12 : end - start;
            NativeEvidence.Frame[] memory part = new NativeEvidence.Frame[](count);
            for (uint256 i; i < count; ++i) {
                part[i] = frames[start + i];
            }
            VM.prank(start < 120 ? address(0xa1) : address(0xb2));
            window.relay(part);
            start += count;
        }
        require(window.height() == end);
    }

    function startWindow(bytes32 grant) internal returns (BlsWindow window) {
        (
            NativeRelay.Start memory anchor,
            NativeRoster.Entry[] memory oldList,
            NativeRoster.Entry[] memory nextList,
            NativeEvidence.Frame[] memory frames
        ) = load();
        window = new BlsWindow(PIN, anchor, grant);
        window.openRoster(20746, oldList);
        relay(window, frames, 287);
        window.openRoster(20747, nextList);
        require(window.head() == HEAD);
    }

    function control() internal view returns (NativeEvidence.Frame memory successor, bytes memory item) {
        return abi.decode(VM.readFileBinary("fixtures/r19/shs/bls-control.abi"), (NativeEvidence.Frame, bytes));
    }
}

contract BlsWindowTest {
    PrefixVm constant vm = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    function testNativeRolloverAndOldVoteWindow() public {
        // Enrollment is opaque in this BLS prefix test. This pin cannot
        // authenticate SHS keys or produce a post-switch block.
        BlsWindow window = PrefixFixture.startWindow(keccak256("prefix-only"));
        require(window.configPin() == 0xf531f09d04e4d6dd15c6c9171a669a416c42fecbe6b8fc5352cc06b2b415e53b);
        require(window.configPin() == NativeDuty.configPin(window.config()));
        require(window.authorized(20747) == 0xae5dfb39fc5d29f76743042e6ce97affe1d67c265d556ee9b40f1d743c60cd3b);
        (bytes32 finalized, uint64 e, uint64 slot, uint64 height,,) = window.latest();
        require(
            e == 33 && slot == 264 && height == 264
                && finalized == 0xa8f9ca62dab2143e0b7e5526a56ffdd44496bfd32eae776079388fb06f0849c5
        );
        Ffg.State memory prior = window.finality();
        require(prior.current.epoch == 34 && prior.currentWeight == 5 && prior.previousWeight == 6);
        Ffg.Weights memory oldList = window.weights(20746);
        Ffg.Weights memory nextList = window.weights(20747);
        require(oldList.w == 6 && oldList.x == 6 && nextList.w == 113464 && nextList.x == 113464);
        (NativeEvidence.Frame memory oldBlock, bytes memory item) = PrefixFixture.control();
        (NativeEvidence.Vote memory vote, uint32[] memory indices) = window.lateVote(288, item, oldBlock.votePoints[0]);
        require(indices.length == 1 && indices[0] == 4 && vote.participants == 1);
        require(vote.digest == 0xd8573428d9196a265a607b58b0890fdd40de3bed183768058fdc6c2d28e66b97);
        require(vote.sourceEpoch == 34 && vote.source == prior.current.root);
        (bytes32 root,,,) = window.targets(35);
        require(vote.target == root && !window.seen(35, window.ids(20746)[4]));
        require(window.activeWeight(20746, 4) == 1 && window.activeWeight(20747, 4) > 1);
        window.lateVote(295, item, oldBlock.votePoints[0]);
        vm.expectRevert(BlsWindow.WrongDuty.selector);
        window.lateVote(296, item, oldBlock.votePoints[0]);
        vm.expectRevert(BlsWindow.WrongDuty.selector);
        window.lateVote(287, item, oldBlock.votePoints[0]);
        require(window.proposerAt(288, window.initialSeed(36), 1) == window.ids(20747)[1]);
        vm.expectRevert(BlsWindow.WrongDuty.selector);
        window.proposerAt(288, bytes32(uint256(1)), 1);
        vm.expectRevert(BlsWindow.WrongDuty.selector);
        window.initialSeed(38);
        NativeEvidence.Frame[] memory one = new NativeEvidence.Frame[](1);
        one[0] = oldBlock;
        vm.expectRevert(BlsWindow.PastCutover.selector);
        window.relay(one);
        require(window.slot() == 287 && window.head() == PrefixFixture.HEAD);
    }

    function testCrossingBatchRollsBack() public {
        (
            NativeRelay.Start memory anchor,
            NativeRoster.Entry[] memory oldList,
            NativeRoster.Entry[] memory nextList,
            NativeEvidence.Frame[] memory frames
        ) = PrefixFixture.load();
        BlsWindow w = new BlsWindow(PrefixFixture.PIN, anchor, keccak256("prefix-only"));
        w.openRoster(20746, oldList);
        PrefixFixture.relay(w, frames, 286);
        w.openRoster(20747, nextList);
        vm.expectRevert(BlsWindow.NotReady.selector);
        w.weights(20747);
        NativeEvidence.Frame[] memory last = new NativeEvidence.Frame[](2);
        last[0] = frames[286];
        (last[1],) = PrefixFixture.control();
        vm.expectRevert(BlsWindow.PastCutover.selector);
        w.relay(last);
        require(w.height() == 286);
        PrefixFixture.relay(w, frames, 287);
        require(w.initialSeed(37) == w.mix());
    }
}
