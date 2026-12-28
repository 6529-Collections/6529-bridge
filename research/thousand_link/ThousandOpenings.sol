// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../src/r19/StateProof.sol";
import {ShsOpenings} from "../../test/r19/shs/ShsOpenings.sol";
import {NativeFfg as Ffg} from "../../test/r19/native/NativeFfg.sol";
import {BlsWindow} from "../../test/r19/shs/BlsWindow.sol";
import {TrialCodec as Wire} from "../../test/r19/shs/TrialCodec.sol";
import {ThousandCodec as Codec} from "./ThousandCodec.sol";

/// The link supplies a registered old window, a P311 header bound to the
/// enrolled branch, and the parent of every projected frame. No opening
/// here is independently sufficient to authenticate a state.
contract ThousandOpenings is ShsOpenings {
    struct Parent {
        Ffg.State ffg;
        bytes seen;
        bytes32 previousSeed;
        bytes32 seed;
        bytes32 mix;
    }

    function _mask(bytes32 root, uint64 epoch, bytes calldata proof) private pure returns (bytes memory) {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(uint16(0x0c19), epoch), proof);
        if (v.length != 133 || bytes8(v[:8]) != 0x0c1900010000007d) revert BadOpening();
        return v[8:];
    }

    function parent(BlsWindow prefix, bytes32 root, bytes[] calldata proofs) external view returns (Parent memory p) {
        if (root == 0 || proofs.length != 6) revert BadOpening();
        p.ffg = _ffg(root, proofs[0]);
        bytes memory prior = _mask(root, 37, proofs[1]);
        p.seen = _mask(root, 38, proofs[2]);
        p.previousSeed = _mix(root, 36, proofs[3]);
        p.seed = _mix(root, 37, proofs[4]);
        p.mix = _mix(root, 38, proofs[5]);

        // Each voter in the fixture is active. All of e37 and every
        // committee except the last one of e38 have been included at P.
        uint32[] memory last = prefix.committeeAt(311, p.previousSeed);
        if (last.length != 125) revert BadOpening();
        bytes memory missing = new bytes(125);
        uint64 weight = p.ffg.previousWeight;
        for (uint256 i; i < last.length; ++i) {
            Codec.mark(missing, last[i]);
            weight -= prefix.activeWeight(20747, last[i]);
        }
        for (uint256 i; i < 125; ++i) {
            if (prior[i] != 0xff || p.seen[i] != ~missing[i]) revert BadOpening();
        }
        if (weight != p.ffg.currentWeight) revert BadOpening();
    }

    function project(BlsWindow prefix, Codec.Frame calldata f, Wire.Context calldata c, bytes memory seen)
        external
        view
        returns (bytes32 head, uint64 weight, bytes memory included)
    {
        head = Codec.root(f, c);
        for (uint256 i; i < f.voters.length; ++i) {
            uint32 index = f.voters[i];
            Codec.mark(seen, index);
            uint64 active = prefix.activeWeight(20747, index);
            if (active == 0) revert BadOpening();
            weight += active;
        }
        if (f.state.height == 312) {
            // The lowest index of the s311 committee is the sole absentee.
            // P contained exactly 875 distinct votes and this frame adds 124.
            bool absent;
            for (uint32 i; i < f.voters[0]; ++i) {
                if (uint8(seen[i / 8]) >> (i % 8) & 1 == 0) absent = true;
            }
            if (!absent) revert BadOpening();
            return (head, weight, new bytes(125));
        }
        if (f.state.height == 320) {
            for (uint256 i; i < 125; ++i) {
                if (seen[i] != 0xff) revert BadOpening();
            }
        }
        included = seen;
    }
}
