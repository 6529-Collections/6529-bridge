// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {UnitVote} from "./UnitVote.sol";
import {UnitRoster} from "./UnitRoster.sol";
import {CheckpointBls} from "../CheckpointBls.sol";
import {NativeEvidence} from "../native/NativeEvidence.sol";
import {NativeRelay} from "../native/NativeRelay.sol";
import {NativeRoster} from "../native/NativeRoster.sol";
import {NativeStanding} from "../native/NativeStanding.sol";

interface UnitVoteVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 selector) external;
    function prank(address sender) external;
}

/// Existing public six-unit fixture, with the same Rule 1 ballot encoding.
/// Separate scale_vote runs exercise the large histories and their short tails.
contract UnitVoteTest {
    UnitVoteVm private constant vm = UnitVoteVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    struct Claim {
        address wallet;
        bytes[3] paths;
        NativeStanding.Opening opening;
    }

    struct Ballot {
        bytes32 seed;
        bytes item;
        bytes points;
        bytes affine;
    }

    UnitRoster private draw;
    UnitVote private verifier;
    Ballot private beforeEpoch;
    Ballot private afterEpoch;

    // The last 32 bytes of the native BlockContext are the RANDAO mix.
    function seed(bytes calldata blockData) external pure returns (bytes32) {
        uint256 start = 422 + 25 * uint256(uint32(bytes4(blockData[322:326])));
        return bytes32(blockData[start + 114:start + 146]);
    }

    function itemOf(bytes calldata blockData) external pure returns (bytes memory) {
        return blockData[blockData.length - 256:];
    }

    function _ballot(bytes32 mix, NativeEvidence.Frame memory frame, NativeRoster.Entry memory entry)
        private
        view
        returns (Ballot memory)
    {
        return Ballot(
            mix, this.itemOf(frame.signedBlock), bytes.concat(entry.pubkey, entry.uncompressed), frame.votePoints[0]
        );
    }

    function setUp() public {
        bytes memory data = vm.readFileBinary("fixtures/r19/native-votes.abi");
        require(sha256(data) == 0xb8fbc7a668416ce7a44808b53bbcc96b32b85e11ba142556dc62dabb2e4077e2);
        (NativeRelay.Start memory s, NativeRoster.Entry[] memory old,, NativeEvidence.Frame[] memory frames,) = abi.decode(
            data, (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[], Claim[])
        );
        require(old.length == 6);
        draw = new UnitRoster(s.state.networkId, s.state.rosterRoot, 6);
        bytes memory entries;
        for (uint256 i; i < old.length; ++i) {
            NativeRoster.Entry memory e = old[i];
            require(e.active && !e.first && e.weight == 1);
            entries = bytes.concat(entries, abi.encodePacked(e.keyId, e.account, e.weight, bytes1(0x02)));
        }
        draw.append(0, entries, "");
        // Duty 63 uses the last mix of epoch 5. Duty 65 uses the last mix
        // of epoch 6. One skipped slot puts block 63 at slot 64.
        beforeEpoch = _ballot(this.seed(frames[46].signedBlock), frames[62], old[5]);
        afterEpoch = _ballot(this.seed(frames[54].signedBlock), frames[64], old[4]);
        draw.prepare(7, beforeEpoch.seed);
        draw.prepare(8, afterEpoch.seed);
        verifier = new UnitVote(address(draw));
    }

    function testVerifiedOnlyAfterPairingAndNoRepeatedSubmission() public {
        require(verifier.roster() == address(draw));
        for (uint256 i; i < 2; ++i) {
            Ballot memory b = i == 0 ? beforeEpoch : afterEpoch;
            vm.prank(address(0x1001));
            require(verifier.prepare(b.seed, b.item, 0, b.points) == 1);
            (uint32 next, bool verified) = verifier.progress(b.seed, b.item);
            require(next == 1 && !verified);
            vm.expectRevert(UnitVote.Incomplete.selector);
            verifier.checked(b.seed, b.item);
            vm.prank(address(0x1002));
            require(verifier.verify(b.seed, b.item, b.affine) == 1);
            require(verifier.checked(b.seed, b.item) == 1);
            vm.expectRevert(UnitVote.AlreadyVerified.selector);
            verifier.verify(b.seed, b.item, b.affine);
            vm.expectRevert(UnitVote.AlreadyVerified.selector);
            verifier.prepare(b.seed, b.item, 0, b.points);
        }
    }

    function testWrongDutyKeyOrEncodingNeverAdvances() public {
        Ballot memory b = beforeEpoch;
        vm.expectRevert(UnitRoster.MissingDuty.selector);
        verifier.prepare(afterEpoch.seed, b.item, 0, b.points);
        vm.expectRevert(UnitVote.BadCommittee.selector);
        verifier.prepare(b.seed, b.item, 0, afterEpoch.points);
        vm.expectRevert(UnitVote.BadPoints.selector);
        verifier.prepare(b.seed, b.item, 0, "");
        b.points[49] ^= 0x01;
        vm.expectRevert(CheckpointBls.InvalidPoint.selector);
        verifier.prepare(b.seed, b.item, 0, b.points);
        (uint32 next, bool done) = verifier.progress(b.seed, b.item);
        require(next == 0 && !done);
    }

    function testIncompleteAndWrongSignatureRetainNoResult() public {
        Ballot memory b = afterEpoch;
        vm.expectRevert(UnitVote.Incomplete.selector);
        verifier.verify(b.seed, b.item, b.affine);
        vm.expectRevert(UnitVote.BadOffset.selector);
        verifier.prepare(b.seed, b.item, 200, b.points);
        verifier.prepare(b.seed, b.item, 0, b.points);
        vm.expectRevert(UnitVote.BadOffset.selector);
        verifier.prepare(b.seed, b.item, 0, b.points);
        vm.expectRevert(CheckpointBls.InvalidPoint.selector);
        verifier.verify(b.seed, b.item, beforeEpoch.affine);
        vm.expectRevert(UnitVote.Incomplete.selector);
        verifier.checked(b.seed, b.item);
        require(verifier.verify(b.seed, b.item, b.affine) == 1);
    }

    function testCacheBindsWholeVoteAndDutySeed() public {
        Ballot memory b = beforeEpoch;
        verifier.prepare(b.seed, b.item, 0, b.points);
        verifier.verify(b.seed, b.item, b.affine);
        vm.expectRevert(UnitVote.Incomplete.selector);
        verifier.checked(afterEpoch.seed, b.item);
        uint256[7] memory positions = [uint256(7), 8, 48, 88, 120, 159, 255];
        for (uint256 i; i < positions.length; ++i) {
            b.item[positions[i]] ^= 0x01;
            vm.expectRevert(UnitVote.Incomplete.selector);
            verifier.checked(b.seed, b.item);
            b.item[positions[i]] ^= 0x01;
        }
        require(verifier.checked(b.seed, b.item) == 1);
    }

    function testNativeCountEntersAggregateAndEmptyCommitteeIsInvalid() public {
        Ballot memory b = beforeEpoch;
        b.item[159] = 0;
        vm.expectRevert(UnitVote.BadCommittee.selector);
        verifier.prepare(b.seed, b.item, 0, b.points);
        b.item[159] = 0x02;
        verifier.prepare(b.seed, b.item, 0, b.points);
        vm.expectRevert(CheckpointBls.BadSignature.selector);
        verifier.verify(b.seed, b.item, b.affine);
        vm.expectRevert(UnitVote.Incomplete.selector);
        verifier.checked(b.seed, b.item);
    }

    function testBadLayoutAndWrongRoster() public {
        Ballot memory b = afterEpoch;
        vm.expectRevert(UnitVote.BadItem.selector);
        verifier.prepare(b.seed, "", 0, b.points);
        vm.expectRevert(UnitVote.BadCommittee.selector);
        verifier.prepare(b.seed, bytes.concat(b.item, hex"00"), 0, b.points);
        b.item[153] = 0;
        vm.expectRevert(UnitVote.BadCommittee.selector);
        verifier.prepare(b.seed, b.item, 0, b.points);
        b.item[153] = 0x01;
        b.item[120] ^= 0x01;
        vm.expectRevert(UnitVote.BadItem.selector);
        verifier.prepare(b.seed, b.item, 0, b.points);
    }
}
