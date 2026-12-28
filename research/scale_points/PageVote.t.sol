// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {PageVote} from "./PageVote.sol";
import {WeightRoll} from "./WeightRoll.sol";
import {UnitRoster} from "../../test/r19/scale/UnitRoster.sol";
import {CheckpointBls} from "../../test/r19/CheckpointBls.sol";
import {NativeEvidence} from "../../test/r19/native/NativeEvidence.sol";
import {NativeRelay} from "../../test/r19/native/NativeRelay.sol";
import {NativeRoster} from "../../test/r19/native/NativeRoster.sol";
import {NativeStanding} from "../../test/r19/native/NativeStanding.sol";

interface PageVoteVm {
    function readFileBinary(string calldata path) external view returns (bytes memory);
    function expectRevert(bytes4 selector) external;
    function prank(address sender) external;
}

/// This checked-in fixture has one signer per nonempty duty. The separate
/// scale runner uses native many-signer ballots and checks every index.
contract PageVoteTest {
    PageVoteVm private constant vm = PageVoteVm(address(uint160(uint256(keccak256("hevm cheat code")))));

    struct Claim {
        address wallet;
        bytes[3] paths;
        NativeStanding.Opening opening;
    }

    struct Ballot {
        bytes32 seed;
        bytes item;
        bytes affine;
    }

    UnitRoster private roster;
    PageVote private verifier;
    bytes private keys;
    bytes private affine;
    bytes private weighted;
    bytes private replaced;
    Ballot private first;
    Ballot private later;

    // Independently derived by rollover.changed on the public six-key sample.
    bytes32 private constant NEW_ROOT = 0x610b4cb8661a13567245c7fadae54718bc52e2ffd570e6cbd9c181bc14e19143;
    bytes32 private constant CHANGED_ROOT = 0xec3c62d2c8f8fdc3463b2292f7c93f11ddddb5f4442980f296391bd9085f4238;

    function decodeVote(bytes calldata mixBlock, bytes calldata blockData, bytes calldata votePoint)
        external
        pure
        returns (Ballot memory)
    {
        uint256 start = 422 + 25 * uint256(uint32(bytes4(mixBlock[322:326])));
        return Ballot(bytes32(mixBlock[start + 114:]), blockData[blockData.length - 256:], votePoint);
    }

    function setUp() public {
        bytes memory data = vm.readFileBinary("fixtures/r19/native-votes.abi");
        require(sha256(data) == 0xb8fbc7a668416ce7a44808b53bbcc96b32b85e11ba142556dc62dabb2e4077e2);
        (NativeRelay.Start memory s, NativeRoster.Entry[] memory old,, NativeEvidence.Frame[] memory frames,) = abi.decode(
            data, (NativeRelay.Start, NativeRoster.Entry[], NativeRoster.Entry[], NativeEvidence.Frame[], Claim[])
        );
        require(old.length == 6);
        roster = new UnitRoster(s.state.networkId, s.state.rosterRoot, 6);
        verifier = new PageVote(address(roster));
        bytes memory rows;
        for (uint64 i; i < 6; ++i) {
            NativeRoster.Entry memory e = old[i];
            require(e.active && !e.first && e.weight == 1);
            rows = bytes.concat(rows, abi.encodePacked(e.keyId, e.account, e.weight, bytes1(0x02)));
            keys = bytes.concat(keys, e.pubkey, e.uncompressed);
            affine = bytes.concat(affine, e.uncompressed);
            weighted = bytes.concat(weighted, abi.encodePacked(e.keyId, e.account, i + 2, bytes1(0x02)));
            // A changed final ID sorts between entries three and four.
            uint64 index = i == 4 ? 5 : i == 5 ? 4 : i;
            bytes32 id = index == 5 ? keccak256("PageVote.sample.replacement") : old[index].keyId;
            replaced = bytes.concat(replaced, abi.encodePacked(id, old[index].account, index + 2, bytes1(0x02)));
        }
        vm.expectRevert(PageVote.BadRoster.selector);
        verifier.append(0, keys);
        roster.append(0, rows, "");
        // Key five signs both duties 63 and 69 on opposite sides of the epoch boundary.
        first = this.decodeVote(frames[46].signedBlock, frames[62].signedBlock, frames[62].votePoints[0]);
        later = this.decodeVote(frames[54].signedBlock, frames[68].signedBlock, frames[68].votePoints[0]);
        roster.prepare(7, first.seed);
        roster.prepare(8, later.seed);
    }

    function testNativePointReuseAcrossDutiesAndRelays() public {
        vm.expectRevert(PageVote.Incomplete.selector);
        verifier.points(0);
        vm.expectRevert(PageVote.Incomplete.selector);
        verifier.verify(first.seed, first.item, first.affine, hex"0005");
        vm.prank(address(0x1234));
        verifier.append(0, keys);
        require(verifier.next() == 6 && keccak256(verifier.points(0)) == keccak256(affine));
        vm.expectRevert(PageVote.BadOffset.selector);
        verifier.points(1);
        for (uint256 i; i < 2; ++i) {
            Ballot memory b = i == 0 ? first : later;
            require(!verifier.verified(b.seed, b.item));
            vm.prank(address(0x5678));
            require(verifier.verify(b.seed, b.item, b.affine, hex"0005") == 1);
            require(verifier.checked(b.seed, b.item) == 1);
            vm.expectRevert(PageVote.AlreadyVerified.selector);
            verifier.verify(b.seed, b.item, b.affine, hex"0005");
        }
    }

    function testValidateEveryKeyBeforeReadingPages() public {
        bytes memory altered = keys;
        altered[49] ^= 0x01;
        vm.expectRevert(CheckpointBls.InvalidPoint.selector);
        verifier.append(0, altered);
        altered = keys;
        altered[720] ^= 0x01;
        vm.expectRevert(PageVote.BadKey.selector);
        verifier.append(0, altered);
        require(verifier.next() == 0 && verifier.ordered() == 0);
        verifier.append(0, keys);
        vm.expectRevert(PageVote.BadOffset.selector);
        verifier.append(0, keys);
    }

    function testExactOrderSeedCountAndSignature() public {
        verifier.append(0, keys);
        Ballot memory b = first;
        vm.expectRevert(UnitRoster.MissingDuty.selector);
        verifier.verify(later.seed, b.item, b.affine, hex"0005");
        vm.expectRevert(PageVote.BadCommittee.selector);
        verifier.verify(b.seed, b.item, b.affine, hex"0004");
        vm.expectRevert(CheckpointBls.InvalidPoint.selector);
        verifier.verify(b.seed, b.item, later.affine, hex"0005");
        b.item[159] = 0;
        vm.expectRevert(PageVote.BadCommittee.selector);
        verifier.verify(b.seed, b.item, b.affine, hex"0005");
        b.item[159] = 0x02;
        vm.expectRevert(CheckpointBls.BadSignature.selector);
        verifier.verify(b.seed, b.item, b.affine, hex"0005");
        vm.expectRevert(PageVote.Incomplete.selector);
        verifier.checked(b.seed, b.item);
        b.item[159] = 0x01;
        require(verifier.verify(b.seed, b.item, b.affine, hex"0005") == 1);
        vm.expectRevert(PageVote.Incomplete.selector);
        verifier.checked(later.seed, b.item);
        b.item[255] ^= 0x01;
        vm.expectRevert(PageVote.Incomplete.selector);
        verifier.checked(b.seed, b.item);
    }

    function testNewWeightsRequireExactOrderedKeyMatch() public {
        vm.expectRevert(WeightRoll.BadRoster.selector);
        new WeightRoll(verifier);
        verifier.append(0, keys);
        WeightRoll roll = new WeightRoll(verifier);
        require(roll.append(NEW_ROOT, false, 0, weighted, ""));
        require(!roll.reusable(NEW_ROOT));
        vm.expectRevert(WeightRoll.Unavailable.selector);
        roll.points(NEW_ROOT, 0);
        vm.expectRevert(WeightRoll.BadProof.selector);
        roll.append(CHANGED_ROOT, true, 0, weighted, "");
        vm.expectRevert(WeightRoll.BadProof.selector);
        roll.append(NEW_ROOT, true, 0, weighted, hex"00");
        require(roll.append(NEW_ROOT, true, 0, weighted, ""));
        require(roll.reusable(NEW_ROOT) && keccak256(roll.points(NEW_ROOT, 0)) == keccak256(affine));
        vm.expectRevert(WeightRoll.ChangedOrder.selector);
        roll.append(CHANGED_ROOT, true, 0, replaced, "");
        require(!roll.reusable(CHANGED_ROOT));
        vm.expectRevert(WeightRoll.Unavailable.selector);
        roll.points(CHANGED_ROOT, 0);
    }
}
