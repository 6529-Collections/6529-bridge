// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../src/r19/StateProof.sol";
import {ShsOpenings} from "../../test/r19/shs/ShsOpenings.sol";
import {NativeFfg as Ffg} from "../../test/r19/native/NativeFfg.sol";

/// P311 only. SeatsLink authenticates the header, height and schedule,
/// then binds P as T's exact parent and verifies the executed T votes.
contract SeatsOpenings is ShsOpenings {
    struct Parent {
        Ffg.State ffg;
        uint64 prior;
        uint64 seen;
        bytes32 previousSeed;
        bytes32 seed;
        bytes32 mix;
    }

    function _mask(bytes32 root, uint64 epoch, bytes calldata proof) private pure returns (uint64 mask) {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(uint16(0x0c19), epoch), proof);
        if (v.length != 16 || bytes8(v[:8]) != 0x0c19000100000008) revert BadOpening();
        // Big-endian length, then bit i%8 of byte i/8 for ordered seat i.
        for (uint64 i; i < 8; ++i) {
            mask |= uint64(uint8(v[8 + i])) << (i * 8);
        }
    }

    function parent(bytes32 root, bytes[] calldata proofs) external pure returns (Parent memory p) {
        if (root == 0 || proofs.length != 6) revert BadOpening();
        p.ffg = _ffg(root, proofs[0]);
        p.prior = _mask(root, 37, proofs[1]);
        p.seen = _mask(root, 38, proofs[2]);
        p.previousSeed = _mix(root, 36, proofs[3]);
        p.seed = _mix(root, 37, proofs[4]);
        p.mix = _mix(root, 38, proofs[5]);
    }
}
