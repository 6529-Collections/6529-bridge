// SPDX-License-Identifier: MIT
pragma solidity 0.8.37;

import {StateProof} from "../../../src/r19/StateProof.sol";
import {NativeFfg as Ffg} from "../native/NativeFfg.sol";

/// @notice Sparse openings for the gapless six-seat, rule-2 trial.
/// @dev The caller authenticates P as the parent of signed T, checks
/// the chain and roster, and applies participation, weight and finality.
/// The supplied root alone confers no authority.
contract ShsOpenings {
    error BadOpening();

    struct Base {
        Ffg.State ffg;
        uint32 prior;
        uint32 seen;
        bytes32 previousSeed;
        bytes32 seed;
        bytes32 mix;
    }

    function _ffg(bytes32 root, bytes calldata proof) internal pure returns (Ffg.State memory s) {
        bytes calldata v = StateProof.verify(root, hex"0c1a", proof);
        if (v.length != 149 || bytes4(v[:4]) != 0x0c1a0001 || uint8(v[4]) >= 16) revert BadOpening();
        s.bits = uint8(v[4]);
        s.previous = Ffg.Point(uint64(bytes8(v[5:13])), bytes32(v[13:45]));
        s.current = Ffg.Point(uint64(bytes8(v[45:53])), bytes32(v[53:85]));
        s.finalized = Ffg.Point(uint64(bytes8(v[85:93])), bytes32(v[93:125]));
        s.previousWeight = uint64(bytes8(v[125:133]));
        s.currentWeight = uint64(bytes8(v[133:141]));
        s.oldestEpoch = uint64(bytes8(v[141:149]));
    }

    function _participants(bytes32 root, uint64 epoch, bytes calldata proof) internal pure returns (uint32) {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(uint16(0x0c19), epoch), proof);
        // V1 bytes length is a big-endian u32. Only six low bits are in use.
        if (v.length != 9 || bytes8(v[:8]) != 0x0c19000100000001 || uint8(v[8]) >= 64) revert BadOpening();
        return uint8(v[8]);
    }

    function _mix(bytes32 root, uint64 epoch, bytes calldata proof) internal pure returns (bytes32 result) {
        bytes calldata v = StateProof.verify(root, abi.encodePacked(uint16(0x0c11), epoch), proof);
        if (v.length != 36 || bytes4(v[:4]) != 0x0c110001) revert BadOpening();
        result = bytes32(v[4:36]);
        if (result == 0) revert BadOpening();
    }

    /// P is the last block of epoch e+1. In this fixture there are no
    /// skipped slots. The signed T that follows starts epoch e+2.
    function base(bytes32 root, uint64 e, bytes[] calldata proofs) external pure returns (Base memory info) {
        if (root == 0 || e < 36 || e > 38 || proofs.length != 6) revert BadOpening();
        info.ffg = _ffg(root, proofs[0]);
        // StateProof verified the full CE StateFields encoding at [38:458].
        // Every other opening must authenticate under exactly the same root.
        bytes calldata f = proofs[0][38:458];
        uint64 slot = 8 * (e + 2) - 1;
        if (
            uint32(bytes4(f[32:36])) != 2 || uint64(bytes8(f[36:44])) != slot
                || uint64(bytes8(f[44:52])) != 20746 * 86400000 + slot * 300000 || uint64(bytes8(f[52:60])) != e + 1
        ) revert BadOpening();
        info.prior = _participants(root, e, proofs[1]);
        info.seen = _participants(root, e + 1, proofs[2]);
        info.previousSeed = _mix(root, e - 1, proofs[3]);
        info.seed = _mix(root, e, proofs[4]);
        info.mix = _mix(root, e + 1, proofs[5]);
    }

    /// Compare each projected state with the exact v1 finality record
    /// under that block's independently reconstructed root.
    function realized(bytes32 root, bytes calldata proof, Ffg.State calldata expected) external pure {
        bytes calldata value = StateProof.verify(root, hex"0c1a", proof);
        if (expected.bits >= 16 || keccak256(value) != keccak256(Ffg.encode(expected))) revert BadOpening();
    }
}
