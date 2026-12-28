// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeRelay} from "./NativeRelay.sol";
import {NativeStanding, INativeSource} from "./NativeStanding.sol";
import {NativeEvidence} from "./NativeEvidence.sol";
import {NativeRoster} from "./NativeRoster.sol";

interface NativeVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 selector) external;
    function prank(address sender) external;
}

contract NativeRelayTest {
    NativeVm constant vm = NativeVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 constant PIN = 0xe2d18d5e2b2183edc0231607414afcd6650ec87966c053ddc1eff25157ec4d8e;

    struct Claim {
        address wallet;
        bytes[3] paths;
        NativeStanding.Opening opening;
    }
    NativeRelay source;
    NativeStanding app;

    function inputs()
        private
        view
        returns (
            NativeRelay.Start memory,
            NativeRoster.Entry[] memory,
            NativeRoster.Entry[] memory,
            NativeEvidence.Frame[] memory,
            Claim[] memory
        )
    {
        return abi.decode(
            vm.readFileBinary("fixtures/r19/native-votes.abi"),
            (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[], Claim[])
        );
    }

    function applyBlocks(NativeEvidence.Frame[] memory frames, uint256 through, address relayer) private {
        uint256 delivered = source.height();
        while (delivered < through) {
            uint256 n = through - delivered > 12 ? 12 : through - delivered;
            NativeEvidence.Frame[] memory part = new NativeEvidence.Frame[](n);
            for (uint256 i; i < n; ++i) {
                part[i] = frames[delivered + i];
            }
            vm.prank(relayer);
            source.relay(part);
            delivered += n;
            require(source.height() == delivered);
        }
    }

    function checkClaim(Claim memory r, uint64 height, uint64 slot, uint32 expectedDay, uint64 walletTdh, uint64 weight)
        private
        view
    {
        (bytes32 root,, uint64 actualSlot, uint64 actualHeight,,) = source.latest();
        require(root != 0 && height == actualHeight && slot == actualSlot);
        (uint32 day, uint64 wallet, uint64 identity,, uint64 auth, uint8 status) =
            app.walletAtLatest(r.wallet, r.paths, r.opening);
        require(day == expectedDay && wallet == walletTdh && wallet == identity && auth == weight && status == 2);
    }

    function testNativeOnlyAcrossMissedSlotAndWeightedHandover() public {
        (
            NativeRelay.Start memory anchor,
            NativeRoster.Entry[] memory oldList,
            NativeRoster.Entry[] memory nextList,
            NativeEvidence.Frame[] memory frames,
            Claim[] memory claim
        ) = inputs();
        source = new NativeRelay(PIN, anchor);
        app = new NativeStanding(INativeSource(address(source)), PIN);
        address first = address(0xa01);
        address other = address(0xa02);
        vm.expectRevert(NativeRelay.NoFinality.selector);
        source.latest();
        vm.prank(other);
        source.openRoster(20746, oldList);
        vm.expectRevert(NativeRoster.WrongRoster.selector);
        source.openRoster(20747, nextList);
        applyBlocks(frames, 39, first);
        vm.expectRevert(StateProof.WrongBlock.selector);
        app.walletAtLatest(claim[0].wallet, claim[0].paths, claim[0].opening);
        applyBlocks(frames, 40, first);
        checkClaim(claim[0], 24, 24, 20746, 25663, 1);
        applyBlocks(frames, 56, first);
        require(source.slot() == 56 && source.skipped() == 0);
        NativeEvidence.Frame[] memory one = new NativeEvidence.Frame[](1);
        one[0] = frames[55];
        vm.expectRevert(NativeRelay.WrongBranch.selector);
        source.relay(one);
        one[0] = frames[57];
        vm.expectRevert(NativeRelay.WrongBranch.selector);
        source.relay(one);
        applyBlocks(frames, 57, other);
        require(source.slot() == 58 && source.skipped() == 1);
        applyBlocks(frames, 79, other);
        checkClaim(claim[1], 63, 64, 20746, 25663, 25663);
        vm.expectRevert(StateProof.WrongBlock.selector);
        app.walletAtLatest(claim[0].wallet, claim[0].paths, claim[0].opening);
        applyBlocks(frames, 263, other);
        bytes32 next = source.announced(20747);
        require(next != 0 && source.authorized(20747) == 0);
        nextList[0].weight++;
        vm.expectRevert(NativeRoster.WrongRoster.selector);
        source.openRoster(20747, nextList);
        nextList[0].weight--;
        vm.expectRevert(NativeRoster.WrongRoster.selector);
        source.openRoster(20747, oldList);
        vm.prank(other);
        source.openRoster(20747, nextList);
        applyBlocks(frames, 278, other);
        require(source.authorized(20747) == 0);
        applyBlocks(frames, 279, other);
        require(source.authorized(20747) == next);
        (bytes32 root, uint256 count, uint64 w, uint64 x, uint64 f) = source.roster(20747);
        require(root == next && count == 6 && w == 113464 && x == w && f == 0);
        applyBlocks(frames, 303, other);
        checkClaim(claim[2], 287, 288, 20746, 25663, 25663);
        applyBlocks(frames, 327, other);
        checkClaim(claim[3], 311, 312, 20747, 26444, 25663);
        require(source.finality().finalized.epoch == 39);
    }

    function testRejectsUntrustedScheduleOmittedVotesAndChangedState() public {
        (NativeRelay.Start memory anchor, NativeRoster.Entry[] memory oldList,, NativeEvidence.Frame[] memory frames,) =
            inputs();
        bytes32 original = anchor.schedule[1];
        anchor.schedule[1] = anchor.schedule[0];
        vm.expectRevert(NativeRelay.WrongBootstrap.selector);
        new NativeRelay(PIN, anchor);
        anchor.schedule[1] = original;
        source = new NativeRelay(PIN, anchor);
        source.openRoster(20746, oldList);
        // Height ten carries the first included vote in this history.
        applyBlocks(frames, 8, address(0xb01));
        bytes32 before = source.head();
        NativeEvidence.Frame[] memory pair = new NativeEvidence.Frame[](2);
        pair[0] = frames[8];
        pair[1] = frames[9];
        require(pair[1].votePoints.length == 1);
        bytes32 prior = pair[1].state.tdhExportHash;
        pair[1].state.tdhExportHash = bytes32(uint256(123));
        vm.expectRevert(NativeEvidence.BadHeader.selector);
        source.relay(pair);
        pair[1].state.tdhExportHash = prior;
        delete pair[1].votePoints;
        vm.expectRevert(NativeEvidence.BadBody.selector);
        source.relay(pair);
        require(source.height() == 8 && source.head() == before);
    }
}
