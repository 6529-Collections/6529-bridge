// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {NativeDuty as D} from "./NativeDuty.sol";
import {NativeShs} from "./NativeShs.sol";
import {NativeShsPieces as P} from "./NativeShsPieces.sol";
import {ShsVm} from "./NativeShs.t.sol";

/// Public synthetic duties and an independently replayed BLS prefix.
/// This checks signatures, times and enrollment against fixed test inputs.
/// Only the native consensus layer may select signers or finalize state.
contract NativeVectorsTest {
    ShsVm private constant VM = ShsVm(address(uint160(uint256(keccak256("hevm cheat code")))));
    bytes32 private constant CONFIG = 0xf531f09d04e4d6dd15c6c9171a669a416c42fecbe6b8fc5352cc06b2b415e53b;
    bytes32 private constant ROSTER = 0xae5dfb39fc5d29f76743042e6ce97affe1d67c265d556ee9b40f1d743c60cd3b;
    bytes32 private constant IDS = 0xbc7549e1e249d2072297b2ee7ef6777a6b3bfc0dd3eab096d348855f9e6466e8;
    bytes32 private constant GRANT = 0x1d3135ac3109b27d2a9becf2748c6c3fc386078da89912a62090dc9e98f2312b;
    bytes32 private constant VECTORS = 0x32cac32a0114977169d5564984bb31b8775b131b8f0d2901cba75d6ca050ff3b;
    NativeShs private verifier;
    D.Enrollment private enrollment;

    struct Vector {
        uint8 role;
        uint64 dutySlot;
        uint64 inclusionSlot;
        uint32 index;
        bytes32 keyId;
        bytes32 nativeDigest;
        uint32 leaf;
        bytes message;
        bytes signature;
    }

    function vectors() private view returns (D.Config memory config, D.Day memory day, Vector[] memory duties) {
        bytes memory data = VM.readFileBinary("fixtures/r19/shs/duties.abi");
        require(keccak256(data) == VECTORS);
        D.Day[] memory lists;
        (config, lists, duties) = abi.decode(data, (D.Config, D.Day[], Vector[]));
        require(lists.length == 1 && lists[0].day == 20747);
        return (config, lists[0], duties);
    }

    function setUp() public {
        verifier = new NativeShs(VM.readFileBinary("fixtures/r19/lean-xmss/init.bin"));
        (D.Config memory c, D.Day memory day,) = vectors();
        require(D.configPin(c) == CONFIG && D.grantPin(CONFIG, day) == GRANT);
        bytes32[] memory ids = new bytes32[](day.grants.length);
        for (uint256 i; i < ids.length; ++i) {
            ids[i] = day.grants[i].keyId;
        }
        require(keccak256(abi.encode(ids)) == IDS);
        D.bindIndexedDay(enrollment, c, D.Clock(20746, 288, 8, 2), day, GRANT, ROSTER, ids);
    }

    function check(D.Config memory c, D.Day memory day, Vector memory v) external view returns (bool) {
        return verify(c, day, v);
    }

    function verify(D.Config memory c, D.Day memory day, Vector memory v) private view returns (bool) {
        return D.verifyDuty(
            verifier,
            c,
            day,
            enrollment.pins[day.day],
            v.role,
            v.dutySlot,
            v.inclusionSlot,
            v.index,
            v.keyId,
            v.nativeDigest,
            v.signature
        );
    }

    function indexedCheck(D.Config memory c, D.Grant memory g, Vector memory v) public view returns (bool) {
        return D.verifyIndexedDuty(
            enrollment,
            verifier,
            c,
            g,
            v.role,
            v.dutySlot,
            v.inclusionSlot,
            v.index,
            v.keyId,
            v.nativeDigest,
            v.signature
        );
    }

    function testAllThreeRolesMatchTheNativeDuties() public view {
        (D.Config memory c, D.Day memory day, Vector[] memory duties) = vectors();
        uint256[4] memory counts;
        for (uint256 i; i < duties.length; ++i) {
            Vector memory v = duties[i];
            D.Grant memory g = day.grants[v.index];
            require(v.dutySlot == g.firstSlot + v.leaf);
            require(
                keccak256(v.message)
                    == keccak256(D.message(CONFIG, GRANT, v.role, v.dutySlot, v.keyId, v.leaf, v.nativeDigest))
            );
            if (v.role == D.RANDAO) {
                require(
                    v.nativeDigest
                        == keccak256(abi.encode(keccak256("6529.ChainRandao.v1"), c.networkId, v.dutySlot / 8))
                );
            }
            require(verify(c, day, v));
            require(indexedCheck(c, g, v));
            ++counts[v.role];
        }
        require(counts[1] == 29 && counts[2] == 41 && counts[3] == 41);
    }

    // The native block at slot 290 carries its own RANDAO authentication
    // and the vote from slot 289. Use its original two-entry descriptor.
    function openVote(bytes calldata piece) external pure returns (bytes memory) {
        return P.open(
            0x19ec4ef83557e35d4d62c0da5e0ac10e954f838e4c47bcc7ebde7b6cf9999945,
            2,
            0x2d7c7b7ad867084ce997159c73b341e7553b83669beb615c8115188bbed42ef7,
            1,
            piece
        );
    }

    function testNativeVoteFromDetachedPath() public {
        (D.Config memory c, D.Day memory day, Vector[] memory duties) = vectors();
        for (uint256 i; i < duties.length; ++i) {
            Vector memory v = duties[i];
            if (v.role != D.VOTE || v.dutySlot != 289) continue;
            require(v.index == 3 && v.inclusionSlot == 290);
            bytes memory piece = bytes.concat(
                hex"0100000001", v.signature, hex"3d6b3a42464c8372b93dcc9500ba0c2b6b099293fdbf2e8a0b802d4761399772"
            );
            v.signature = this.openVote(piece);
            require(verify(c, day, v));
            require(indexedCheck(c, day.grants[v.index], v));
            piece[piece.length - 1] ^= 0x01;
            VM.expectRevert(P.WrongCommitment.selector);
            this.openVote(piece);
            return;
        }
        revert("missing native vote at slot 289");
    }

    function testRejectChangesToNativeDutyAndIndex() public {
        (D.Config memory c, D.Day memory day, Vector[] memory duties) = vectors();
        Vector memory v = duties[0];
        v.nativeDigest ^= bytes32(uint256(1));
        VM.expectRevert(NativeShs.InvalidSignature.selector);
        this.check(c, day, v);
        VM.expectRevert(NativeShs.InvalidSignature.selector);
        this.indexedCheck(c, day.grants[v.index], v);
        v.nativeDigest ^= bytes32(uint256(1));
        v.signature[3] ^= 0x01;
        VM.expectRevert(NativeShs.WrongLeaf.selector);
        this.check(c, day, v);
        VM.expectRevert(NativeShs.WrongLeaf.selector);
        this.indexedCheck(c, day.grants[v.index], v);
        v.signature[3] ^= 0x01;
        v.index = type(uint32).max;
        VM.expectRevert(D.WrongSigner.selector);
        this.check(c, day, v);
        VM.expectRevert(D.WrongSigner.selector);
        this.indexedCheck(c, day.grants[0], v);
    }

    function testRejectChangesToAssignmentOrSchedule() public {
        (D.Config memory c, D.Day memory day, Vector[] memory duties) = vectors();
        Vector memory v = duties[0];
        c.scheduleRoot ^= bytes32(uint256(1));
        VM.expectRevert(D.WrongGrant.selector);
        this.check(c, day, v);
        VM.expectRevert(D.WrongGrant.selector);
        this.indexedCheck(c, day.grants[v.index], v);
        c.scheduleRoot ^= bytes32(uint256(1));
        day.grants[v.index].firstSlot++;
        VM.expectRevert(D.WrongGrant.selector);
        this.check(c, day, v);
        VM.expectRevert(D.WrongGrant.selector);
        this.indexedCheck(c, day.grants[v.index], v);
    }

    function testVoteInclusionDoesNotChangeTheSignedSlot() public {
        (D.Config memory c, D.Day memory day, Vector[] memory duties) = vectors();
        for (uint256 i; i < duties.length; ++i) {
            Vector memory v = duties[i];
            if (v.role != D.VOTE) continue;
            v.inclusionSlot = (v.dutySlot / 8 + 2) * 8 - 1;
            require(verify(c, day, v));
            require(indexedCheck(c, day.grants[v.index], v));
            ++v.inclusionSlot;
            VM.expectRevert(D.WrongSlot.selector);
            this.check(c, day, v);
            VM.expectRevert(D.WrongSlot.selector);
            this.indexedCheck(c, day.grants[v.index], v);
            return;
        }
        revert("missing native vote");
    }

    function testProposalAndRandaoCannotSubstitute() public {
        (D.Config memory c, D.Day memory day, Vector[] memory duties) = vectors();
        for (uint256 i; i < duties.length; ++i) {
            Vector memory v = duties[i];
            if (v.role != D.PROPOSAL) continue;
            v.role = D.RANDAO;
            VM.expectRevert(NativeShs.InvalidSignature.selector);
            this.check(c, day, v);
            VM.expectRevert(NativeShs.InvalidSignature.selector);
            this.indexedCheck(c, day.grants[v.index], v);
            return;
        }
        revert("missing proposal");
    }
}
