// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";
import {BlsWindow} from "./BlsWindow.sol";
import {PrefixVm} from "./BlsWindow.t.sol";
import {NativeDuty as D} from "./NativeDuty.sol";
import {NativeShs} from "./NativeShs.sol";
import {RotationDuties} from "./RotationDuties.sol";
import {RotationRoster} from "./RotationRoster.sol";
import {RotationFixture as Fixture} from "./RotationFixture.sol";
import {TrialCodec as Wire} from "./TrialCodec.sol";

/// Focus on enrollment and the signed day boundary. The relay separately
/// verifies native finality and derives the two authenticated fix roots.
contract RotationDutiesTest {
    PrefixVm private constant VM = PrefixVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant FIRST_MANIFEST = 0xd4c425965a5cbf9afd503ca981b21f0888c121019941afc7c7e55c6a15fc0128;
    bytes32 private constant SECOND_MANIFEST = 0x7974eabaffd49a2a0d24793add02bcf40d5dbae63174d1831cb51c75c5531e59;
    BlsWindow private prefix;
    RotationDuties private duties;
    RotationRoster private lists;
    bytes32 private fix;
    bytes32 private parent;

    function setUp() public {
        prefix = Fixture.window();
        lists = new RotationRoster();
        duties = new RotationDuties(prefix, Fixture.verifier(), lists);
        (fix,,,,,) = prefix.latest();
        parent = prefix.head();
    }

    function testOnlyControllerCanUseAnAuthenticatedRoster() public {
        RotationDuties.Setup memory first = Fixture.day(20747);
        bytes32 root = first.grants.rosterRoot;
        VM.prank(address(0x1001));
        lists.install(20747, root, first.entries);
        require(lists.dayOf(root) == 20747 && duties.roster(20747) == 0);
        VM.expectRevert(RotationDuties.WrongController.selector);
        VM.prank(address(0x1001));
        duties.install(fix, parent, first);
        VM.expectRevert(RotationDuties.WrongFix.selector);
        duties.install(fix, parent ^ bytes32(uint256(1)), first);
        VM.expectRevert(RotationDuties.WrongFix.selector);
        duties.install(fix ^ bytes32(uint256(1)), parent, first);
        duties.install(fix, parent, first);
        require(duties.roster(20747) == root && duties.manifest(20747) == FIRST_MANIFEST);
        VM.expectRevert(RotationDuties.BadSetup.selector);
        duties.install(fix, parent, first);
    }

    function testTwoDistinctOpeningsRequiredAtSameFix() public {
        RotationDuties.Setup memory first = Fixture.day(20747);
        RotationDuties.Setup memory second = Fixture.day(20748);
        VM.expectRevert(RotationDuties.WrongFix.selector);
        duties.install(fix, parent, second);
        bytes memory proof = first.rosterProof;
        first.rosterProof = "";
        VM.expectRevert(StateProof.InvalidProof.selector);
        duties.install(fix, parent, first);
        first.rosterProof = first.registration;
        VM.expectRevert(StateProof.WrongKey.selector);
        duties.install(fix, parent, first);
        first.rosterProof = second.rosterProof;
        VM.expectRevert(StateProof.WrongBlock.selector);
        duties.install(fix, parent, first);
        first.rosterProof = proof;
        first.registration = "";
        VM.expectRevert(StateProof.InvalidProof.selector);
        duties.install(fix, parent, first);
        require(duties.manifest(20747) == 0 && duties.manifest(20748) == 0);
    }

    function testGrantAndOpeningAreIndependentOfTheCache() public {
        RotationDuties.Setup memory first = Fixture.day(20747);
        first.heads[0] ^= bytes32(uint256(1));
        VM.expectRevert(RotationDuties.WrongRegistration.selector);
        duties.install(fix, parent, first);
        first.heads[0] ^= bytes32(uint256(1));
        first.grants.grants[0].keys[0][0] ^= 0x01;
        VM.expectRevert(D.WrongGrant.selector);
        duties.install(fix, parent, first);
        VM.expectRevert(RotationRoster.UnknownList.selector);
        lists.dayOf(first.grants.rosterRoot);
        require(duties.manifest(20747) == 0 && duties.roster(20747) == 0);
    }

    function point(Wire.Frame calldata f) external pure returns (bytes32 root, Ffg.Point memory current) {
        bytes calldata p = f.finality;
        root = Wire.blockRoot(f.state, bytes32(p[6:38]));
        bytes calldata v = StateProof.verify(root, hex"0c1a", p);
        require(v.length == 149 && bytes4(v[:4]) == 0x0c1a0001);
        current = Ffg.Point(uint64(bytes8(v[45:53])), bytes32(v[53:85]));
    }

    function _both() private returns (Wire.Frame[] memory frames) {
        (frames,,) = Fixture.suffix();
        require(frames.length == 329);
        duties.install(fix, parent, Fixture.day(20747));
        Wire.Frame memory transition = frames[576 - 288];
        (bytes32 firstRoot,) = this.point(transition);
        VM.expectRevert(RotationDuties.InvalidDuty.selector);
        duties.checkProposal(576, transition.proposer, firstRoot, transition.proposal);
        (bytes32 oldFix,) = this.point(frames[552 - 288]);
        (bytes32 activationParent,) = this.point(frames[575 - 288]);
        RotationDuties.Setup memory second = Fixture.day(20748);
        VM.expectRevert(StateProof.WrongBlock.selector);
        duties.install(fix, activationParent, second);
        duties.install(oldFix, activationParent, second);
    }

    function testRemovedSeatAndChangedWeightDoNotRewritePriorDay() public {
        _both();
        bytes32 old = duties.roster(20747);
        bytes32 next = duties.roster(20748);
        require(old != next && duties.manifest(20747) == FIRST_MANIFEST && duties.manifest(20748) == SECOND_MANIFEST);
        bytes32[] memory priorIds = lists.ids(old);
        bytes32[] memory currentIds = lists.ids(next);
        require(priorIds.length == 6 && currentIds.length == 5);
        for (uint32 i; i < 5; ++i) {
            uint32 before = i < 2 ? i : i + 1;
            require(currentIds[i] == priorIds[before] && currentIds[i] != priorIds[2]);
            require(lists.activeWeight(next, i) == lists.activeWeight(old, before) + (i == 0 ? 2500 : 0));
        }
    }

    /// The voter signs its slot's head and source, before the including
    /// block runs any transition into a new epoch or roster.
    function _vote(Wire.Frame[] memory rows, uint64 slot, bytes32 seed, uint32 day) private returns (uint64) {
        Wire.Frame memory frame = rows[slot + 1 - 288];
        (bytes32 blockRoot, Ffg.Point memory source) = this.point(rows[slot - 288]);
        (bytes32 target,) = this.point(rows[slot / 8 * 8 - 288]);
        bytes32 roster = duties.roster(day);
        (bytes32 digest, uint64 weight) = duties.checkVote(
            slot, slot + 1, frame.voter, seed, blockRoot, source.epoch, source.root, target, frame.vote
        );
        require(weight == lists.activeWeight(roster, frame.voter));
        if (slot == 575) {
            require(frame.voter == 3 && weight == 16_500);
            // The same key moves to seat 2 in the incoming list. The old
            // vote must still use the committee index of its own day.
            VM.expectRevert(RotationDuties.InvalidDuty.selector);
            duties.checkVote(slot, slot + 1, 2, seed, blockRoot, source.epoch, source.root, target, frame.vote);
        }
        require(
            digest
                == keccak256(
                    abi.encode(
                        keccak256("6529.ChainVote.v1"),
                        duties.network(),
                        slot,
                        blockRoot,
                        source.epoch,
                        source.root,
                        slot / 8,
                        target,
                        roster
                    )
                )
        );
        return weight;
    }

    function _lastAndFirstEpoch(Wire.Frame[] memory rows, bytes32 oldSeed, bytes32 newSeed) private {
        uint64 prior;
        uint64 current;
        for (uint64 slot = 568; slot < 584; ++slot) {
            if (slot == 575) require(prior == 90_000);
            if (rows[slot + 1 - 288].vote.length == 0) continue;
            if (slot < 576) prior += _vote(rows, slot, oldSeed, 20747);
            else current += _vote(rows, slot, newSeed, 20748);
        }
        // These are sums of signed duties. The relay separately checks
        // the timing and accounting of the first included vote in FFG.
        require(prior == 106_500 && current == 90_000);
    }

    function _mix(bytes32 previous, bytes32 opening) private pure returns (bytes32) {
        return
            keccak256(abi.encode(keccak256("6529.ChainRandaoMix.v1"), previous, keccak256(abi.encodePacked(opening))));
    }

    function checkLeafIndices(Wire.Frame calldata f) external pure {
        require(f.vote.length == 2264 && bytes4(f.vote[:4]) == 0x0000011f);
        require(bytes4(f.proposal[:4]) == 0x00000000 && bytes4(f.randao[:4]) == 0x00000000);
    }

    function testOldVoteCrossesIntoBlockWithNewProposalAndRandaoKeys() public {
        Wire.Frame[] memory rows = _both();
        bytes32 mix = prefix.mix();
        bytes32 oldSeed;
        bytes32 newSeed;
        for (uint64 slot = 288; slot <= 576; ++slot) {
            Wire.Frame memory f = rows[slot - 288];
            bytes32 previous = mix;
            mix = _mix(previous, f.opening);
            if (slot == 559) oldSeed = mix;
            if (slot == 567) newSeed = mix;
            if (slot == 575 || slot == 576) {
                (bytes32 root,) = this.point(f);
                duties.checkProposal(slot, f.proposer, root, f.proposal);
                require(duties.revealed(slot, f.proposer, f.opening, previous, f.randao) == mix);
                if (slot == 576) {
                    VM.expectRevert(RotationDuties.BadReveal.selector);
                    duties.revealed(slot, f.proposer, rows[575 - 288].opening, previous, f.randao);
                }
            }
        }
        Wire.Frame memory transition = rows[576 - 288];
        this.checkLeafIndices(transition);
        _lastAndFirstEpoch(rows, oldSeed, newSeed);
        (bytes32 newRoot,) = this.point(transition);
        VM.expectRevert(NativeShs.WrongLeaf.selector);
        duties.checkProposal(576, transition.proposer, newRoot, rows[575 - 288].proposal);
        VM.expectRevert(NativeShs.InvalidSignature.selector);
        duties.checkProposal(576, transition.proposer, newRoot, rows[0].proposal);
        VM.expectRevert(NativeShs.InvalidSignature.selector);
        duties.checkProposal(576, transition.proposer, newRoot, transition.randao);
        VM.expectRevert(RotationDuties.InvalidDuty.selector);
        duties.checkProposal(287, transition.proposer, newRoot, transition.proposal);
        VM.expectRevert(RotationDuties.InvalidDuty.selector);
        duties.checkProposal(864, transition.proposer, newRoot, transition.proposal);
    }
}
