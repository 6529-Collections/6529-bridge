// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeRelay} from "./NativeRelay.sol";
import {NativeEvidence} from "./NativeEvidence.sol";
import {NativeRoster} from "./NativeRoster.sol";
import {NativeFfg} from "./NativeFfg.sol";
import {CheckpointBls} from "../CheckpointBls.sol";

interface TurnVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 reason) external;
    function prank(address caller) external;
}

/// The reference relay waits for a finalized announcement, even when
/// the next list has already been opened. This branch reaches slot 288
/// before any such checkpoint has finalized under the old roster.
contract TurnRefusalTest {
    TurnVm private constant vm = TurnVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant PIN = 0xc2759b6ea1882790ea891971fc4138c3fd48477ac4e0fad1f078370477793bce;
    bytes32 private constant FIXTURE = 0x6879d61ef7c69c975fce7d19c221c5c7030fd73984b4f4d1520a288530d7ee35;
    bytes32 private constant NEXT = 0x2d398ccd63ea544b964f3ab026b73cf4a2deb986100b7db2abd7a14054750ed4;
    bytes32 private constant AT_264 = 0xa413f8324aad98285c7784de3e2b7a09ec844ccb5725dab62243c36d327858dc;
    bytes32 private constant AT_287 = 0x20b8904714b74cde69ec4fa0f206b1a1fbba9747a1620f17284138ce95222c23;
    bytes32 private constant FINAL = 0x5989a65d867f8b2e25fdede58012dd1e4d9a7094826b80c951ba629632067114;
    NativeRelay private source;

    function _through(NativeEvidence.Frame[] memory frames, uint256 last) private {
        uint256 first = source.height();
        while (first < last) {
            uint256 n = last - first > 12 ? 12 : last - first;
            NativeEvidence.Frame[] memory part = new NativeEvidence.Frame[](n);
            for (uint256 i; i < n; ++i) {
                part[i] = frames[first + i];
            }
            source.relay(part);
            first += n;
            require(source.height() == first);
        }
    }

    function _stagedOnly() private view {
        (bytes32 root, uint256 seats, uint64 total, uint64 active, uint64 first) = source.roster(20747);
        require(root == NEXT && seats == 6 && total == 113464 && active == total && first == 0);
        require(source.announced(20747) == NEXT && source.authorized(20747) == 0);
    }

    function _checkpoint() private view {
        (bytes32 root, uint64 epoch, uint64 slot, uint64 height, uint32 rule, uint64 time) = source.latest();
        require(root == FINAL && epoch == 31 && slot == 248 && height == 216 && rule == 1 && time == 1792528800000);
        (bytes32 nextEpoch,,,) = source.targets(36);
        require(nextEpoch == 0);
        _stagedOnly();
    }

    // Include first-vote participation. A reverted attempt at height 246
    // must leave the slot-286 voter available for the next valid batch.
    function _snapshot(NativeRoster.Entry[] memory oldRoster) private view returns (bytes32) {
        uint256 participants;
        for (uint256 i; i < oldRoster.length; ++i) {
            if (source.seen(35, oldRoster[i].keyId)) participants |= 1 << i;
        }
        return keccak256(
            abi.encode(
                source.height(),
                source.slot(),
                source.head(),
                source.mix(),
                source.skipped(),
                source.backups(),
                source.finality(),
                participants
            )
        );
    }

    // Independently check the genuine incoming proposal, reveal and body.
    // Possession of a valid signature cannot authorize a new roster.
    function checkProposal(NativeEvidence.Frame calldata frame, NativeRoster.Entry[] calldata entries) external view {
        bytes calldata blockBytes = frame.signedBlock;
        require(frame.state.height == 247 && frame.state.rosterRoot == NEXT);
        require(uint64(bytes8(blockBytes[44:])) == 288 && bytes32(blockBytes[60:]) == AT_287);
        bytes32 id = bytes32(blockBytes[92:]);
        for (uint256 i; i < entries.length; ++i) {
            if (entries[i].keyId != id) continue;
            bytes memory key = CheckpointBls.key(entries[i].pubkey, entries[i].uncompressed);
            (bytes32 root,,) = source.verifier().blockEvidence(frame, source.head(), source.mix(), key);
            require(root == 0xe11f40b587eddd41ec2c7c85fad784dfca461a70e53914de5007b7b14fce59d2);
            return;
        }
        revert();
    }

    function testAnnouncedAndOpenedRosterStillRequiresFinality() external {
        bytes memory raw = vm.readFileBinary("fixtures/r19/native/turn-refusal.abi");
        require(sha256(raw) == FIXTURE);
        (
            NativeRelay.Start memory initial,
            NativeRoster.Entry[] memory oldRoster,
            NativeRoster.Entry[] memory incoming,
            NativeEvidence.Frame[] memory frames
        ) = abi.decode(raw, (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[]));
        require(frames.length == 247);
        source = new NativeRelay(PIN, initial);
        source.openRoster(20746, oldRoster);
        _through(frames, 229);
        require(source.slot() == 263 && source.announced(20747) == 0);
        _through(frames, 230);
        require(source.slot() == 264 && source.head() == AT_264 && source.announced(20747) == NEXT);
        source.openRoster(20747, incoming);
        _stagedOnly();
        _through(frames, 245);
        _checkpoint();
        require(source.slot() == 286 && source.finality().currentWeight == 3);

        NativeEvidence.Frame[] memory batch = new NativeEvidence.Frame[](2);
        batch[0] = frames[245];
        batch[1] = frames[246];
        bytes32 beforeBatch = _snapshot(oldRoster);
        vm.expectRevert(NativeRelay.UnknownRoster.selector);
        source.relay(batch);
        require(_snapshot(oldRoster) == beforeBatch);
        _checkpoint();

        // Relaying just the first item now succeeds and counts its vote once.
        _through(frames, 246);
        require(source.head() == AT_287 && source.slot() == 287 && source.skipped() == 41);
        NativeFfg.State memory f = source.finality();
        require(f.bits == 14 && f.previousWeight == 5 && f.currentWeight == 4);
        require(f.current.epoch == 33 && f.current.root == AT_264);
        require(f.finalized.epoch == 31 && f.finalized.root == FINAL);
        this.checkProposal(frames[246], incoming);

        bytes32 beforeSingle = _snapshot(oldRoster);
        NativeEvidence.Frame[] memory single = new NativeEvidence.Frame[](1);
        single[0] = frames[246];
        vm.prank(address(0xB02));
        vm.expectRevert(NativeRelay.UnknownRoster.selector);
        source.relay(single);
        require(_snapshot(oldRoster) == beforeSingle);
        _checkpoint();
    }
}
